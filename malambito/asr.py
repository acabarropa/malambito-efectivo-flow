"""Transcripción en la nube con Gemini o Groq (Whisper): uno es el principal y el otro, el respaldo."""
from __future__ import annotations

import logging
import threading

import httpx

from . import gemini, groq
from .audio import to_wav_bytes

log = logging.getLogger(__name__)


class GroqBlocked(RuntimeError):
    """Groq no está disponible ahora (red, VPN, límite): toca usar el respaldo."""


class Transcriber:
    """Misma forma que antes (load_async/unload/ready), pero no hay nada que cargar."""

    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.ready = threading.Event()
        self.ready.set()
        self.loading = False
        self.load_error: str | None = None
        self.model: str | None = None  # el modelo que se usó la última vez
        self.cleaned = False

    @property
    def loaded(self) -> bool:
        return True

    @property
    def device(self) -> str:
        return self.model or f"groq/{self.cfg['asr'].get('modelo_groq', groq.ASR_MODELS[0])}"

    def load_async(self, on_done=None) -> None:
        if on_done:
            on_done(None)

    def unload(self) -> None:
        pass

    def _prompt(self) -> str | None:
        words = self.cfg.get("diccionario") or []
        return (", ".join(words) + ".") if words else None

    def _language(self) -> str | None:
        lang = self.cfg.get("idioma", "es")
        return None if lang == "auto" else lang

    def transcribe(self, audio: bytes) -> str:
        if len(audio) < 3200:  # menos de 0,1 s
            return ""
        self.cleaned = False  # True si Gemini ya devolvió el texto limpio en el mismo paso
        # El motor principal va primero; el otro es el respaldo.
        main = self.cfg["asr"].get("motor", "gemini")
        order = ["gemini", "groq"] if main == "gemini" else ["groq", "gemini"]
        errors = []
        for engine in order:
            try:
                if engine == "gemini":
                    if not gemini.key():
                        raise RuntimeError("falta la clave de Gemini")
                    self.model = "gemini/" + gemini.pick(self.cfg["asr"].get("modelo_gemini"))
                    model = self.model.split("/", 1)[1]
                    return gemini.transcribe(audio, self.cfg.get("diccionario"), model)
                if not groq.key():
                    raise RuntimeError("falta la clave de Groq")
                if groq.is_down():
                    raise RuntimeError("Groq bloqueado hace poco")
                try:
                    text = self._groq(audio)
                except GroqBlocked:
                    groq.mark_down()
                    raise
                groq.mark_up()
                return text
            except Exception as e:  # noqa: BLE001
                errors.append(f"{engine}: {e}")
                log.warning("Transcripción con %s falló (%s)", engine, e)
        raise RuntimeError(" · ".join(errors))

    def _groq(self, audio: bytes) -> str:
        model = groq.pick(groq.ASR_MODELS, self.cfg["asr"].get("modelo_groq"))
        self.model = "groq/" + model
        data = {"model": model, "response_format": "json", "temperature": "0"}
        if self._language():
            data["language"] = self._language()
        if self._prompt():
            data["prompt"] = self._prompt()
        try:
            r = httpx.post(
                groq.BASE_URL + "/audio/transcriptions",
                headers=groq.headers(),
                files={"file": ("audio.wav", to_wav_bytes(audio), "audio/wav")},
                data=data,
                timeout=httpx.Timeout(60, connect=6),
            )
        except httpx.TransportError as e:
            raise GroqBlocked(f"sin conexión con Groq: {type(e).__name__}") from e
        if r.status_code == 401:
            raise RuntimeError("Groq rechazó la clave")
        if r.status_code == 403:
            raise GroqBlocked("Groq bloquea tu conexión (¿VPN?)")
        if r.status_code == 429:
            raise GroqBlocked("Groq: límite gratuito alcanzado")
        if r.status_code >= 500:
            raise GroqBlocked(f"Groq caído ({r.status_code})")
        r.raise_for_status()
        return (r.json().get("text") or "").strip()
