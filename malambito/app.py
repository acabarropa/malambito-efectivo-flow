"""Orquesta todo: atajo de teclado → grabar → transcribir → limpiar → pegar."""
from __future__ import annotations

import json
import logging
import os
import queue
import socket
import threading
import time
import tkinter as tk

import httpx

from . import config as cfgmod
from . import gemini, groq
from .asr import Transcriber
from .audio import Recorder
from .cleanup import clean
from .hotkeys import HOLD_KEYS, MODIFIER_VKS, Keyboard
from .panel import Panel
from .paste import paste_text
from .tray import Tray
from .ui import Pill

log = logging.getLogger(__name__)

CONTROL_PORT = 47613  # el acceso directo usa este puerto para reabrir el panel
DOUBLE_TAP = 0.45  # segundos entre dos toques para activar manos libres


class App:
    def __init__(self, show_panel: bool = True) -> None:
        self.cfg = cfgmod.load()
        self.root = tk.Tk()
        self.root.withdraw()
        self.ui_queue: queue.Queue = queue.Queue()
        self.recorder = Recorder()
        self.transcriber = Transcriber(self.cfg)
        self.pill = Pill(self.root, lambda: self.recorder.level)
        self.panel = Panel(self.root, self)
        self.tray = Tray(self)
        self.show_panel_on_start = show_panel

        self.enabled = True
        self.state = "idle"  # idle | grabando | ocupado
        self.phase: str | None = None  # lo que ve el panel
        self.phase_msg = ""
        self.phase_until = 0.0
        self.hold_mode = False
        self.rec_start = 0.0
        self.last: dict | None = None
        self.last_activity = time.time()
        self.last_key = ""
        self._key_held = False  # para ignorar la autorrepetición de la tecla mantenida
        self._last_tap = 0.0  # cuándo terminó el último toque corto (para el doble toque)
        self.hook = Keyboard(self._on_key)
        self.groq_status: tuple[bool | None, str] = (None, "comprobando…")
        self.cleanup_status: tuple[bool | None, str] = (None, "comprobando…")
        self.gemini_status: tuple[bool | None, str] = (None, "")
        self._lock = threading.Lock()
        self._mic_cache: tuple[float, str] = (0.0, "")

    # ---------- arranque ----------
    def run(self) -> None:
        self.tray.start()
        self._start_keyboard()
        self._start_control_server()
        threading.Thread(target=self._cleanup_watch, daemon=True, name="estado-groq").start()
        self.root.after(30, self._drain_ui)
        if self.show_panel_on_start:
            self.root.after(100, self.panel.show)
        log.info("malambitoefectivoflow en marcha. Tecla: %s", self.cfg["tecla"])
        self.root.mainloop()

    def _start_keyboard(self) -> None:
        self.hook.start()
        if self.hook.error:
            log.error("Teclado: %s", self.hook.error)
            self.ui("error", self.hook.error, hold=8)

    def asr_status(self) -> tuple[bool | None, str]:
        """(ok, texto) de la transcripción, para el panel."""
        g_ok, g_txt = self.groq_status
        groq_ok = bool(g_ok) and not groq.is_down()
        gem_ok, gem_txt = self.gemini_status
        if self.cfg["asr"].get("motor", "gemini") == "gemini":
            if gem_ok:
                return (True, gem_txt + (" · respaldo Groq listo" if groq_ok else ""))
            if groq_ok:
                return (True, f"{g_txt} (respaldo) · {gem_txt or 'falta la clave de Gemini'}")
            return (gem_ok, gem_txt or "falta la clave de Gemini (abajo)")
        if groq_ok:
            return (True, g_txt + (" · respaldo Gemini listo" if gem_ok else ""))
        if gem_ok:
            return (True, f"{gem_txt} (respaldo) · Groq no disponible")
        return self.groq_status

    def mic_name(self) -> str:
        t, name = self._mic_cache
        if time.time() - t < 3:
            return name
        try:
            import sounddevice as sd

            name = sd.query_devices(kind="input")["name"]
        except Exception:  # noqa: BLE001
            name = ""
        self._mic_cache = (time.time(), name)
        return name

    # ---------- estado de Groq y la limpieza (hilo aparte, cada 5 min o al cambiar algo) ----------
    def _cleanup_watch(self) -> None:
        while True:
            try:
                self._check_status()
            except Exception as e:  # noqa: BLE001
                self.cleanup_status = (False, f"error: {e}")
            for _ in range(3000):
                if getattr(self, "_recheck", False):
                    self._recheck = False
                    break
                time.sleep(0.1)

    def _check_status(self) -> None:
        # Groq: ¿hay clave y funciona?
        if not groq.key():
            self.groq_status = (False, "falta la clave de Groq (abajo)")
        else:
            try:
                ids = groq.list_models()
                asr = groq.pick(groq.ASR_MODELS, self.cfg["asr"].get("modelo_groq"))
                self.groq_status = (True, f"Whisper en Groq · {asr}") if asr in ids else (False, "Groq sin Whisper")
            except Exception as e:  # noqa: BLE001
                self.groq_status = (False, str(e))
                if "bloquea" in str(e) or isinstance(e, httpx.TransportError):
                    groq.mark_down(300)
        # Gemini
        if not gemini.key():
            self.gemini_status = (None, "")
        else:
            try:
                self.gemini_status = (True, f"Gemini · {gemini.pick(self.cfg['asr'].get('modelo_gemini'))}")
            except Exception as e:  # noqa: BLE001
                self.gemini_status = (False, f"Gemini: {e}")
        # Limpieza
        motor = self.cfg["limpieza"]["motor"]
        if motor == "ninguno":
            self.cleanup_status = (None, "desactivada: pega lo que entienda Whisper")
            return
        prov = self.cfg["proveedores"].get(motor, {})
        if prov.get("clave") and not cfgmod.get_key(prov["clave"]):
            self.cleanup_status = (False, f"{motor}: falta la clave")
        elif motor == "gemini":
            if self.gemini_status[0]:
                self.cleanup_status = (True, self.gemini_status[1])
            elif self.groq_status[0] and not groq.is_down():
                self.cleanup_status = (True, "Groq (respaldo)")
            else:
                self.cleanup_status = (self.gemini_status[0], self.gemini_status[1] or "falta la clave de Gemini")
        elif "api.groq.com" in prov.get("base_url", ""):
            ok = self.groq_status[0]
            model = groq.pick(groq.TEXT_MODELS, prov["modelo"]) if ok else prov["modelo"]
            if ok and not groq.is_down():
                self.cleanup_status = (True, f"Groq · {model}")
            elif self.gemini_status[0]:
                self.cleanup_status = (True, "Gemini (respaldo)")
            else:
                self.cleanup_status = (ok, f"Groq · {model}")
        else:
            self.cleanup_status = (True, f"{motor} · {prov.get('modelo', '')}")

    def set_api_key(self, name: str, value: str) -> None:
        cfgmod.set_key(name, value.strip())
        if name == "groq":
            groq.forget_models()
            groq.mark_up()
            self.groq_status = (None, "comprobando la clave…")
        else:
            gemini.forget_models()
            self.gemini_status = (None, "comprobando…")
        self._recheck = True

    def set_groq_key(self, value: str) -> None:
        self.set_api_key("groq", value)

    # ---------- teclado ----------
    def _on_key(self, is_down: bool, vk: int, name: str) -> None:
        """Mantener la tecla = dictar. Doble toque = manos libres (un toque más para terminar)."""
        hold_vk = HOLD_KEYS.get(self.cfg["tecla"], HOLD_KEYS["alt gr"])
        if vk == hold_vk and not is_down and self.state != "grabando":
            self._key_held = False  # soltada mientras procesaba: nada más que hacer
            return
        if not self.enabled or self.state == "ocupado":
            return
        if is_down:
            self.last_key = name  # el panel la muestra para saber qué tecla le llega

        if vk == hold_vk:
            if is_down:
                if self._key_held:  # autorrepetición mientras se mantiene
                    return
                self._key_held = True
                if self.state == "grabando" and not self.hold_mode:
                    self._stop()  # fin de manos libres
                elif self.state == "idle":
                    double = time.time() - self._last_tap < DOUBLE_TAP
                    self._last_tap = 0.0
                    self._start(hold=not double)
            else:
                self._key_held = False
                if self.state == "grabando" and self.hold_mode:
                    if self._stop() == "toque":
                        self._last_tap = time.time()
            return

        if is_down and vk not in MODIFIER_VKS:
            self._last_tap = 0.0
            if self.state == "grabando" and self.hold_mode:
                # Era una combinación (Alt Gr+2 = @, Ctrl+C…), no un dictado.
                self._cancel()

    # ---------- grabación ----------
    def _start(self, hold: bool) -> None:
        with self._lock:
            if self.state != "idle":
                return
            try:
                self.recorder.start()
            except Exception as e:  # noqa: BLE001
                log.exception("No se pudo abrir el micrófono")
                self.ui("error", f"micrófono: {e}", hold=4)
                return
            self.state = "grabando"
            self.hold_mode = hold
            self.rec_start = started = time.time()
            self.last_activity = self.rec_start
        log.info("Grabando (%s)", "manteniendo la tecla" if hold else "manos libres")
        if not hold:
            self.ui("grabando")
            return
        # Con la tecla mantenida, la pastilla aparece solo si de verdad estás dictando
        # (no al escribir Alt Gr+2 = @ ni en toques cortos).
        def show_if_still_recording():
            if self.state == "grabando" and self.rec_start == started:
                self.ui("grabando")

        delay = float(self.cfg.get("duracion_minima", 0.35))
        threading.Timer(delay, show_if_still_recording).start()

    def _cancel(self) -> None:
        with self._lock:
            if self.state != "grabando":
                return
            self.recorder.stop()
            self.state = "idle"
        self.ui(None)

    def _stop(self) -> str | None:
        """Devuelve "toque" si fue demasiado corto para ser un dictado."""
        with self._lock:
            if self.state != "grabando":
                return None
            duration = time.time() - self.rec_start
            audio = self.recorder.stop()
            if duration < float(self.cfg.get("duracion_minima", 0.35)):
                self.state = "idle"
                self.ui(None)
                return "toque"
            self.state = "ocupado"
        threading.Thread(target=self._process, args=(audio, duration), daemon=True, name="proceso").start()
        return "dictado"

    def _process(self, audio, duration: float) -> None:
        t0 = time.time()
        try:
            self.ui("transcribiendo")
            raw = self.transcriber.transcribe(audio)
            t_asr = time.time() - t0
            if not raw:
                log.info("Dictado de %.1fs sin voz: no pego nada", duration)
                self.ui("info", "no se oyó nada", hold=1.5)
                return
            text, used = raw, "crudo"
            if self.transcriber.cleaned:
                used = "gemini (1 paso)"
            elif self.cfg["limpieza"]["motor"] != "ninguno":
                self.ui("limpiando")
                try:
                    text, used = clean(raw, self.cfg)
                except Exception as e:  # noqa: BLE001
                    log.exception("Falló la limpieza; pego el texto crudo")
                    text, used = raw, f"crudo (error: {e})"
            self.ui("pegando")
            paste_text(text, self.cfg)
            total = time.time() - t0
            log.info("Dictado %.1fs · asr %.2fs · total %.2fs · %s", duration, t_asr, total, used)
            self._save_history(raw, text, used, duration, total)
            if used.startswith("crudo (error"):
                self.ui("error", "limpieza falló: pegué el crudo", hold=3)
            else:
                self.ui("info", "pegado ✓", hold=0.8)
        except Exception as e:  # noqa: BLE001
            log.exception("Error procesando el dictado")
            saved = self._save_failed_audio(audio)
            msg = str(e) + (" · audio guardado" if saved else "")
            self.ui("error", msg, hold=6)
        finally:
            self.last_activity = time.time()
            self.state = "idle"

    def _save_failed_audio(self, audio) -> bool:
        """Guarda el audio de un dictado fallido para no perderlo (se puede reintentar luego)."""
        try:
            from .audio import to_wav_bytes

            folder = cfgmod.DATA_DIR / "fallidos"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / (time.strftime("%Y%m%d-%H%M%S") + ".wav")
            path.write_bytes(to_wav_bytes(audio))
            log.info("Audio del dictado fallido guardado en %s", path)
            return True
        except Exception:  # noqa: BLE001
            log.exception("No pude guardar el audio fallido")
            return False

    def _save_history(self, raw: str, text: str, used: str, duration: float, total: float) -> None:
        entry = {
            "fecha": time.strftime("%Y-%m-%d %H:%M:%S"),
            "segundos_audio": round(duration, 2),
            "segundos_proceso": round(total, 2),
            "limpieza": used,
            "crudo": raw,
            "texto": text,
        }
        self.last = entry
        with open(cfgmod.HISTORY_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    # ---------- acciones del panel y la bandeja ----------
    def set_enabled(self, on: bool) -> None:
        if on == self.enabled:
            return
        self.enabled = on
        if on:
            self._start_keyboard()
        else:
            self._cancel()
            self.hook.stop()  # deja de mirar el teclado
        self._recheck = True
        self.tray.set_paused(not on)
        self.ui("info", "encendido" if on else "apagado", hold=1.5)
        log.info("Dictado %s", "encendido" if on else "apagado")

    def set_cleanup_engine(self, name: str) -> None:
        self.cfg["limpieza"]["motor"] = name
        cfgmod.save(self.cfg)
        self.cleanup_status = (None, "comprobando…")
        self._recheck = True
        self.ui("info", f"limpieza: {name}", hold=1.5)

    def set_hold_key(self, key: str) -> None:
        self.cfg["tecla"] = key
        cfgmod.save(self.cfg)
        self._key_held = False
        self._last_tap = 0.0
        log.info("Tecla para dictar: %s", key)

    def add_word(self, word: str) -> bool:
        word = " ".join(word.split())
        words = self.cfg.setdefault("diccionario", [])
        if not word or word.lower() in (w.lower() for w in words):
            return False
        words.append(word)
        cfgmod.save(self.cfg)
        return True

    def remove_word(self, word: str) -> None:
        words = self.cfg.setdefault("diccionario", [])
        if word in words:
            words.remove(word)
            cfgmod.save(self.cfg)

    def reload_config(self) -> None:
        new = cfgmod.load()
        self.cfg.clear()
        self.cfg.update(new)
        self._recheck = True
        self.ui("info", "configuración recargada", hold=1.5)

    def open_panel(self) -> None:
        self.ui_queue.put(("__panel__", "", 0))

    def open_keys(self) -> None:
        self.ui_queue.put(("__keys__", "", 0))

    def quit(self) -> None:
        self.ui_queue.put(("__quit__", "", 0))

    def _shutdown(self) -> None:
        """Cierra de verdad: teclado, micrófono y el propio proceso."""
        log.info("Cerrando malambitoefectivoflow")
        try:
            self.hook.stop()
            self.recorder.stop()
            self.tray.stop()
            self.root.destroy()
        except Exception:  # noqa: BLE001
            log.exception("Error al cerrar")
        finally:
            logging.shutdown()
            os._exit(0)  # sin hilos colgando en segundo plano

    # ---------- segunda instancia → reabrir panel ----------
    def _start_control_server(self) -> None:
        def serve():
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                srv.bind(("127.0.0.1", CONTROL_PORT))
            except OSError:
                log.warning("Puerto de control ocupado; el acceso directo no podrá reabrir el panel")
                return
            srv.listen(2)
            while True:
                conn, _ = srv.accept()
                with conn:
                    cmd = conn.recv(16).strip()
                    if cmd == b"show":
                        self.open_panel()
                    elif cmd == b"keys":
                        self.open_keys()
                    elif cmd in (b"on", b"off"):
                        self.root.after(0, self.set_enabled, cmd == b"on")
                    elif cmd == b"quit":
                        self.quit()

        threading.Thread(target=serve, daemon=True, name="control").start()

    # ---------- puente hacia el hilo de Tk ----------
    def ui(self, mode, message: str = "", hold: float = 0.0) -> None:
        if mode in ("info", "error"):
            self.phase_msg = message
            self.phase_until = time.time() + max(hold, 2.5)
        self.phase = mode
        self.ui_queue.put((mode, message, hold))

    def _drain_ui(self) -> None:
        try:
            while True:
                mode, message, hold = self.ui_queue.get_nowait()
                if mode == "__quit__":
                    self._shutdown()
                    return
                if mode == "__panel__":
                    self.panel.show()
                    continue
                if mode == "__keys__":
                    self.panel.show()
                    self.panel.open_keys()
                    continue
                self.pill.set_state(mode, message, hold)
        except queue.Empty:
            pass
        self.root.after(30, self._drain_ui)
