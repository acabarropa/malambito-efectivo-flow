"""Panel de control: ¿está funcionando?, encender/apagar, cómo se usa y una zona de prueba.

Las claves de API viven en una ventana aparte (botón «API keys»).
"""
from __future__ import annotations

import collections
import logging
import math
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser

from PIL import ImageTk

from . import config as cfgmod
from . import gemini, groq, shortcuts
from .icons import make_icon, set_window_icon
from .plataforma import KEYSTORE, open_path
from .theme import AMBER, CARD, CHIP, FAINT, FG, FIELD, LINE, MINT, MUTED, PANEL_BG, REC, font, scale
from .widgets import Card, Dot, Pill, ScrollArea, Switch, dark_titlebar, field, rounded, work_area_height

log = logging.getLogger(__name__)

KEY_NAMES = {
    "alt gr": "Alt Gr",
    "caps lock": "Bloq Mayús",
    "f9": "F9",
    "right ctrl": "Ctrl derecho",
    "ctrl": "Ctrl",
    "right shift": "Shift derecho",
    "shift": "Shift",
    "space": "Espacio",
    "right alt": "Alt derecho",
}

PLACEHOLDER = "Haz clic aquí, mantén {tecla}, habla y suelta."
BARS = 40


def human_key(combo: str) -> str:
    return "+".join(KEY_NAMES.get(k.strip(), k.strip().capitalize()) for k in combo.split("+"))


def status_color(ok) -> str:
    return MINT if ok else (AMBER if ok is None else REC)


class Panel:
    WIDTH = 460
    MARGIN = 20

    def __init__(self, root: tk.Tk, app) -> None:
        self.root = root
        self.app = app
        self.win: tk.Toplevel | None = None
        self.keys: KeysWindow | None = None
        self.s = scale(root)
        self._mic_checked = 0.0
        self._levels = collections.deque([0.0] * BARS, maxlen=BARS)
        self._refreshing = False

    def px(self, n: float) -> int:
        return int(n * self.s)

    # ---------- abrir / cerrar ----------
    def show(self) -> None:
        if self.win is not None and self.win.winfo_exists():
            self.win.deiconify()
            self.win.lift()
            self.win.focus_force()
            if not self._refreshing:
                self.win.after(50, self._refresh)
            return
        self._build()

    def hide(self) -> None:
        if self.keys is not None:
            self.keys.close()
        if self.win is not None:
            self.win.withdraw()

    def open_keys(self) -> None:
        if self.keys is None or not self.keys.alive():
            self.keys = KeysWindow(self)
        else:
            self.keys.show()

    # ---------- piezas ----------
    def _section(self, parent, title: str) -> None:
        tk.Label(parent, text=title.upper(), bg=PANEL_BG, fg=FAINT, font=font(8, "semibold")).pack(
            anchor="w", padx=self.px(self.MARGIN + 4), pady=(self.px(16), self.px(7))
        )

    def _card(self, parent, pad: int = 18, fill: str = CARD) -> Card:
        c = Card(parent, bg=PANEL_BG, fill=fill, radius=self.px(16), pad=self.px(pad))
        c.pack(fill="x", padx=self.px(self.MARGIN))
        return c

    def _pill(self, parent, text, command, kind="default", bg=CARD, size=9):
        return Pill(parent, text, command, bg=bg, kind=kind, s=self.s, size=size)

    def _menu_pill(self, parent, options: list[tuple[str, str]], current, on_pick) -> Pill:
        """Píldora que abre un menú desplegable."""
        pill = self._pill(parent, f"{current}  ▾", lambda: None)

        def popup():
            m = tk.Menu(
                self.win, tearoff=0, bg=CARD, fg=FG, activebackground=MINT, activeforeground="#04140e",
                font=font(9), bd=0, relief="flat",
            )
            for label, value in options:
                m.add_command(label=label, command=lambda v=value: on_pick(v))
            m.tk_popup(pill.winfo_rootx(), pill.winfo_rooty() + pill.winfo_height() + self.px(4))

        pill.command = popup
        return pill

    # ---------- construcción ----------
    def _build(self) -> None:
        w = tk.Toplevel(self.root)
        self.win = w
        w.title("malambitoefectivoflow")
        w.configure(bg=PANEL_BG)
        w.resizable(False, False)
        set_window_icon(w)
        w.protocol("WM_DELETE_WINDOW", self.hide)
        w.withdraw()
        self.area = ScrollArea(w, bg=PANEL_BG)
        self.area.pack(fill="both", expand=True)
        win_root, w = w, self.area.body  # todo el contenido va dentro del área con scroll
        cfg = self.app.cfg
        tecla = human_key(cfg["tecla"])
        inner = self.px(self.WIDTH - 2 * self.MARGIN - 36)  # ancho útil dentro de una tarjeta

        # Cabecera
        head = tk.Frame(w, bg=PANEL_BG)
        head.pack(fill="x", padx=self.px(self.MARGIN), pady=(self.px(20), 0))
        self._logo = ImageTk.PhotoImage(make_icon(self.px(38)))
        tk.Label(head, image=self._logo, bg=PANEL_BG).pack(side="left")
        titles = tk.Frame(head, bg=PANEL_BG)
        titles.pack(side="left", padx=(self.px(12), 0))
        tk.Label(titles, text="malambito", bg=PANEL_BG, fg=FG, font=font(15, "semibold")).pack(anchor="w")
        tk.Label(titles, text="efectivoflow · dictado por voz", bg=PANEL_BG, fg=MUTED, font=font(9)).pack(anchor="w")
        Pill(head, "API keys", self.open_keys, bg=PANEL_BG, kind="ghost", s=self.s, size=9).pack(side="right")

        # Héroe: estado + interruptor + onda
        hero = self._card(w, pad=20)
        hero.pack_configure(pady=(self.px(18), 0))
        top = tk.Frame(hero.body, bg=CARD)
        top.pack(fill="x")
        txt = tk.Frame(top, bg=CARD)
        txt.pack(side="left", fill="x", expand=True)
        self.lbl_state = tk.Label(txt, bg=CARD, fg=FG, font=font(19, "semibold"), anchor="w")
        self.lbl_state.pack(fill="x")
        self.lbl_phase = tk.Label(
            txt, bg=CARD, fg=MUTED, font=font(9), anchor="w", justify="left", wraplength=inner - self.px(70)
        )
        self.lbl_phase.pack(fill="x", pady=(self.px(2), 0))
        self.switch = Switch(top, bg=CARD, s=self.s, command=lambda: (self.app.set_enabled(not self.app.enabled), self._update()))
        self.switch.pack(side="right", anchor="n", pady=(self.px(6), 0))
        self.wave = tk.Canvas(hero.body, height=self.px(36), bg=CARD, highlightthickness=0, bd=0)
        self.wave.pack(fill="x", pady=(self.px(12), 0))

        # Aviso si falta la clave principal
        self.banner = Card(w, bg=PANEL_BG, fill="#2a2110", radius=self.px(14), pad=self.px(14), outline="#4a3a16")
        brow = tk.Frame(self.banner.body, bg="#2a2110")
        brow.pack(fill="x")
        tk.Label(
            brow, text="Falta la clave de Gemini: sin ella no puede transcribir.", bg="#2a2110", fg=AMBER,
            font=font(9, "medium"), anchor="w", justify="left", wraplength=inner - self.px(120),
        ).pack(side="left", fill="x", expand=True)
        Pill(brow, "Añadir clave", self.open_keys, bg="#2a2110", kind="primary", s=self.s, size=9).pack(side="right")
        self._banner_shown = False
        self._banner_anchor = hero

        # Estado
        self._section(w, "Estado")
        card = self._card(w, pad=6)
        self.dots, self.values = {}, {}
        rows = (("voz", "Voz a texto"), ("limpieza", "Limpieza"), ("mic", "Micrófono"), ("tecla", "Tecla"))
        for i, (key, label) in enumerate(rows):
            if i:
                tk.Frame(card.body, bg=LINE, height=1).pack(fill="x", padx=self.px(12))
            row = tk.Frame(card.body, bg=CARD)
            row.pack(fill="x", padx=self.px(12), pady=self.px(10))
            dot = Dot(row, bg=CARD, s=self.s)
            dot.pack(side="left", padx=(0, self.px(10)))
            tk.Label(row, text=label, bg=CARD, fg=MUTED, font=font(9), width=11, anchor="w").pack(side="left")
            if key == "limpieza":
                engines = [("Sin limpieza", "ninguno")] + [(n.capitalize(), n) for n in cfg["proveedores"]]
                self.engine_pill = self._menu_pill(
                    row, engines, self._engine_label(cfg["limpieza"]["motor"]), self._pick_engine
                )
                self.engine_pill.pack(side="right")
            if key == "tecla":
                keys = [(human_key(k), k) for k in ("right ctrl", "alt gr", "right shift", "caps lock", "f9")]
                self._menu_pill(row, keys, tecla, self._set_key).pack(side="right")
            val = tk.Label(
                row, bg=CARD, fg=FG, font=font(9), anchor="w", justify="left", wraplength=self.px(200)
            )
            val.pack(side="left", fill="x", expand=True)
            self.dots[key], self.values[key] = dot, val

        # Cómo se usa
        self._section(w, "Cómo se usa")
        card = self._card(w, pad=18)
        for i, (key, desc) in enumerate(
            (
                (tecla, "Mantén pulsado, habla y suelta."),
                (f"{tecla} ×2", "Manos libres: doble toque para empezar, un toque para terminar."),
                ("Otra tecla", f"Mientras mantienes {tecla}, cancela el dictado."),
            )
        ):
            row = tk.Frame(card.body, bg=CARD)
            row.pack(fill="x", pady=(0 if i == 0 else self.px(10), 0))
            cap = tk.Frame(row, bg=CARD, width=self.px(120))
            cap.pack(side="left", fill="y")
            cap.pack_propagate(False)
            self._keycap(cap, key).pack(anchor="w")
            tk.Label(
                row, text=desc, bg=CARD, fg=FG, font=font(9), anchor="w", justify="left", wraplength=inner - self.px(124)
            ).pack(side="left", fill="x", expand=True)
            cap.configure(height=max(self.px(26), row.winfo_reqheight()))
        tk.Label(
            card.body, text="El texto se pega donde esté el cursor, en cualquier programa.",
            bg=CARD, fg=MUTED, font=font(8), anchor="w",
        ).pack(fill="x", pady=(self.px(12), 0))

        # Palabras especiales
        self._section(w, "Palabras especiales")
        card = self._card(w, pad=18)
        tk.Label(
            card.body, text="Nombres, marcas o palabras raras que quieres que escriba bien.",
            bg=CARD, fg=MUTED, font=font(9), anchor="w", justify="left", wraplength=inner,
        ).pack(fill="x")
        self.words_frame = tk.Frame(card.body, bg=CARD, height=self.px(30))
        self.words_frame.pack(fill="x", pady=(self.px(10), self.px(12)))
        add_row = tk.Frame(card.body, bg=CARD)
        add_row.pack(fill="x")
        box, self.word_entry = field(add_row, CARD, self.s)
        box.pack(side="left", fill="x", expand=True)
        self.word_entry.bind("<Return>", lambda e: self._add_word())
        self._pill(add_row, "Añadir", self._add_word, kind="primary").pack(side="left", padx=(self.px(10), 0))
        self._render_words()

        # Zona de prueba
        self._section(w, "Pruébalo aquí")
        card = self._card(w, pad=18)
        tbox = Card(card.body, bg=CARD, fill=FIELD, radius=self.px(12), pad=self.px(12), outline=LINE)
        tbox.pack(fill="x")
        self.placeholder = PLACEHOLDER.format(tecla=tecla)
        self.test = tk.Text(
            tbox.body, height=3, width=10, wrap="word", bg=FIELD, fg=FAINT, insertbackground=FG, relief="flat",
            font=font(10), bd=0, highlightthickness=0,
        )
        self.test.pack(fill="x")
        self.test.insert("1.0", self.placeholder)
        self.test.bind("<FocusIn>", lambda e: (self._clear_placeholder(), tbox.set_fill(FIELD, MINT)))
        self.test.bind("<FocusOut>", lambda e: tbox.set_fill(FIELD, LINE))
        self.lbl_last = tk.Label(card.body, bg=CARD, fg=MUTED, font=font(8), anchor="w", justify="left", wraplength=inner)
        self.lbl_last.pack(fill="x", pady=(self.px(10), 0))

        # Pie
        foot = tk.Frame(w, bg=PANEL_BG)
        foot.pack(fill="x", padx=self.px(self.MARGIN + 2), pady=(self.px(20), 0))
        self.startup_switch = Switch(foot, bg=PANEL_BG, s=self.s, w=36, h=20, command=self._toggle_startup)
        self.startup_switch.pack(side="left")
        self.startup_switch.set(shortcuts.startup_enabled())
        tk.Label(foot, text="Arrancar al iniciar sesión", bg=PANEL_BG, fg=FG, font=font(9)).pack(side="left", padx=(self.px(10), 0))
        btns = tk.Frame(w, bg=PANEL_BG)
        btns.pack(fill="x", padx=self.px(self.MARGIN), pady=(self.px(14), 0))
        self._pill(btns, "Historial", lambda: open_path(cfgmod.HISTORY_PATH), kind="ghost", bg=PANEL_BG).pack(side="left")
        self._pill(btns, "Configuración", lambda: open_path(cfgmod.CONFIG_PATH), kind="ghost", bg=PANEL_BG).pack(
            side="left", padx=(self.px(8), 0)
        )
        self._pill(btns, "Cerrar malambito", self.app.quit, kind="danger", bg=PANEL_BG).pack(side="right")
        tk.Label(
            w, text="Cerrar esta ventana no apaga malambito: sigue en la bandeja, junto al reloj.",
            bg=PANEL_BG, fg=FAINT, font=font(8),
        ).pack(anchor="w", padx=self.px(self.MARGIN + 2), pady=(self.px(14), self.px(18)))

        w = win_root
        dark_titlebar(w, PANEL_BG)
        w.update_idletasks()
        w.geometry(f"{self.px(self.WIDTH)}x{self.px(600)}")
        w.deiconify()
        w.after(60, lambda: self._fit_window(center=True))
        w.after(250, self._fit_window)
        w.lift()
        w.focus_force()
        w.after(80, self._refresh)

    def _keycap(self, parent, text: str) -> tk.Canvas:
        f = tkfont.Font(font=font(9, "medium"))
        cw, ch = f.measure(text) + self.px(18), f.metrics("linespace") + self.px(10)
        c = tk.Canvas(parent, width=cw, height=ch, bg=CARD, highlightthickness=0, bd=0)
        img = rounded(cw, ch, self.px(7), CHIP, CARD, LINE)
        c._img = img
        c.create_image(0, 0, image=img, anchor="nw")
        c.create_text(cw / 2, ch / 2, text=text, fill=FG, font=font(9, "medium"))
        return c

    def _fit_window(self, center: bool = False) -> None:
        w = self.win
        if w is None or not w.winfo_exists():
            return
        w.update_idletasks()
        width = self.px(self.WIDTH)
        height = min(self.area.body.winfo_reqheight(), work_area_height(w) - self.px(70))
        if center:
            x = (w.winfo_screenwidth() - width) // 2
            y = max(0, (work_area_height(w) - height) // 2 - self.px(16))
            w.geometry(f"{width}x{height}+{x}+{y}")
        else:
            w.geometry(f"{width}x{height}")

    # ---------- acciones ----------
    def _engine_label(self, motor: str) -> str:
        return "Sin limpieza" if motor == "ninguno" else motor.capitalize()

    def _pick_engine(self, motor: str) -> None:
        self.app.set_cleanup_engine(motor)
        self.engine_pill.set_text(f"{self._engine_label(motor)}  ▾")

    def _set_key(self, key: str) -> None:
        self.app.set_hold_key(key)
        # Rehacer el panel para que todo muestre la tecla nueva.
        geo = self.win.geometry()
        self.win.destroy()
        self.win = None
        self._refreshing = False
        self._build()
        self.win.geometry(geo)

    def _toggle_startup(self) -> None:
        want = not shortcuts.startup_enabled()
        try:
            shortcuts.set_startup(want)
        except Exception:  # noqa: BLE001
            pass
        self.startup_switch.set(shortcuts.startup_enabled())

    def _clear_placeholder(self) -> None:
        if self.test.get("1.0", "end-1c") == self.placeholder:
            self.test.delete("1.0", "end")
            self.test.configure(fg=FG)

    # ---------- palabras especiales ----------
    def _render_words(self) -> None:
        box = self.words_frame
        for child in box.winfo_children():
            child.destroy()
        words = self.app.cfg.get("diccionario") or []
        chips = []
        if not words:
            chips.append(tk.Label(box, text="Aún no hay ninguna.", bg=CARD, fg=FAINT, font=font(9)))
        for word in words:
            chips.append(Pill(box, f"{word}   ✕", lambda w=word: self._remove_word(w), bg=CARD, s=self.s, size=9))
        box.after(30, lambda: self._layout_words(chips))

    def _layout_words(self, chips) -> None:
        box = self.words_frame
        box.update_idletasks()
        avail = box.winfo_width() if box.winfo_width() > 1 else self.px(self.WIDTH - 80)
        gap = self.px(6)
        x = y = row_h = 0
        for chip in chips:
            cw, ch = chip.winfo_reqwidth(), chip.winfo_reqheight()
            if x and x + cw > avail:
                x, y, row_h = 0, y + row_h + gap, 0
            chip.place(x=x, y=y)
            x += cw + gap
            row_h = max(row_h, ch)
        box.configure(height=max(y + row_h, self.px(20)))
        self.win.after(20, self._fit_window)

    def _add_word(self) -> None:
        added = False
        for word in self.word_entry.get().split(","):
            added |= self.app.add_word(word)
        self.word_entry.delete(0, "end")
        if added:
            self._render_words()

    def _remove_word(self, word: str) -> None:
        self.app.remove_word(word)
        self._render_words()

    # ---------- refresco ----------
    def _refresh(self) -> None:
        # Solo se refresca mientras el panel está a la vista; escondido no gasta nada.
        if self.win is None or not self.win.winfo_exists() or not self.win.winfo_viewable():
            self._refreshing = False
            return
        self._refreshing = True
        try:
            self._update()
            if self.keys is not None and self.keys.alive():
                self.keys.update()
        finally:
            fast = self.app.phase in ("grabando", "transcribiendo", "limpiando", "pegando")
            self.win.after(50 if fast else 400, self._refresh)

    def _draw_wave(self, mode: str, color: str) -> None:
        c = self.wave
        c.delete("all")
        width, h = c.winfo_width(), int(c.cget("height"))
        if width <= 1:
            return
        step = width / BARS
        bw = max(2, int(step * 0.45))
        t = time.time()
        for i in range(BARS):
            if mode == "rec":
                v = self._levels[i]
            elif mode == "busy":
                v = 0.18 + 0.22 * (0.5 + 0.5 * math.sin(t * 6 - i * 0.35))
            else:
                v = 0.0
            bh = max(bw, int(v * h))
            x = int(i * step + (step - bw) / 2)
            y0 = (h - bh) // 2
            c.create_rectangle(x, y0, x + bw, y0 + bh, fill=color, outline="")

    def _update(self) -> None:
        app, now = self.app, time.time()
        on = app.enabled
        self.switch.set(on)

        # Fase actual
        phase = app.phase
        tecla = human_key(app.cfg["tecla"])
        wave_mode, wave_color = "idle", LINE
        if not on:
            state, sub, color = "Apagado", "No escucha el teclado. Toca el interruptor para encender.", MUTED
        elif phase == "grabando":
            secs = int(now - app.rec_start)
            state, sub, color = "Escuchando…", f"{secs // 60}:{secs % 60:02d} · suelta {tecla} para terminar", REC
            wave_mode, wave_color = "rec", REC
        elif phase == "transcribiendo":
            state, sub, color = "Transcribiendo…", "La IA está pasando tu voz a texto", AMBER
            wave_mode, wave_color = "busy", AMBER
        elif phase == "limpiando":
            state, sub, color = "Puliendo…", "Quitando muletillas y poniendo puntuación", MINT
            wave_mode, wave_color = "busy", MINT
        elif phase == "pegando":
            state, sub, color = "Pegando…", "", MINT
            wave_mode, wave_color = "busy", MINT
        elif phase in ("error", "info") and now < app.phase_until:
            state, sub, color = "Listo", app.phase_msg, (REC if phase == "error" else MINT)
        else:
            state, sub, color = "Listo", f"Mantén {tecla} y habla.", MUTED
        self.lbl_state.configure(text=state, fg=FG if on else MUTED)
        self.lbl_phase.configure(text=sub, fg=color)
        lv = min(1.0, app.recorder.level * 14) if phase == "grabando" else 0.0
        self._levels.append(lv)
        self._draw_wave(wave_mode, wave_color)

        # Aviso de clave
        need = not gemini.key() and app.cfg["asr"].get("motor", "gemini") == "gemini" and not groq.key()
        if need != self._banner_shown:
            self._banner_shown = need
            if need:
                self.banner.pack(fill="x", padx=self.px(self.MARGIN), pady=(self.px(12), 0), after=self._banner_anchor)
            else:
                self.banner.pack_forget()
            self.win.after(20, self._fit_window)

        # Piezas
        ok, text = app.asr_status()
        self.dots["voz"].set(status_color(ok))
        self.values["voz"].configure(text=text)
        ok, text = app.cleanup_status
        self.dots["limpieza"].set(MINT if ok else (FAINT if ok is None else REC))
        self.values["limpieza"].configure(text=text)
        if now - self._mic_checked > 3:
            self._mic_checked = now
            name = app.mic_name()
            self.dots["mic"].set(MINT if name else REC)
            self.values["mic"].configure(text=name or "no encuentro ningún micrófono")
        pressed = app.last_key
        problem = app.hook.error
        self.dots["tecla"].set(REC if problem else MINT if on else FAINT)
        self.values["tecla"].configure(
            text=problem or (f"última: {human_key(pressed)}" if pressed else "pulsa una tecla para verla")
        )

        # Último dictado
        last = app.last
        if last:
            self.lbl_last.configure(
                text=f"Último dictado · {last['fecha'][11:16]} · {last['segundos_audio']:.1f} s de audio · "
                f"listo en {last['segundos_proceso']:.1f} s · {last['limpieza']}"
            )
        else:
            self.lbl_last.configure(text="Todavía no has dictado nada en esta sesión.")


class KeysWindow:
    """Ventana aparte para pegar las claves de API."""

    PROVIDERS = (
        ("gemini", "Google Gemini", "Principal",
         "Gratis con tu cuenta de Google y funciona con VPN. Pulsa «Create API key», cópiala y pégala aquí.",
         gemini.KEYS_URL, gemini),
        ("groq", "Groq", "Respaldo",
         "Opcional. Si Gemini falla o llega al límite gratis, malambito usa Groq. Ojo: Groq bloquea algunas IPs de VPN.",
         groq.KEYS_URL, groq),
    )

    def __init__(self, panel: Panel) -> None:
        self.panel = panel
        self.app = panel.app
        px = panel.px
        w = tk.Toplevel(panel.win or panel.root)
        self.win = w
        w.title("API keys · malambito")
        w.configure(bg=PANEL_BG)
        w.resizable(False, False)
        set_window_icon(w)
        w.withdraw()
        if panel.win is not None:
            w.transient(panel.win)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda e: self.close())
        inner = px(Panel.WIDTH - 2 * Panel.MARGIN - 40)

        tk.Label(w, text="API keys", bg=PANEL_BG, fg=FG, font=font(16, "semibold")).pack(
            anchor="w", padx=px(Panel.MARGIN + 2), pady=(px(20), 0)
        )
        tk.Label(
            w, text=f"Se guardan en {KEYSTORE}, nunca en archivos.",
            bg=PANEL_BG, fg=MUTED, font=font(9), anchor="w", justify="left", wraplength=inner + px(30),
        ).pack(anchor="w", padx=px(Panel.MARGIN + 2), pady=(px(2), 0))

        self.rows = {}
        for name, title, badge, help_text, url, mod in self.PROVIDERS:
            card = Card(w, bg=PANEL_BG, fill=CARD, radius=px(16), pad=px(20))
            card.pack(fill="x", padx=px(Panel.MARGIN), pady=(px(16), 0))
            b = card.body
            top = tk.Frame(b, bg=CARD)
            top.pack(fill="x")
            tk.Label(top, text=title, bg=CARD, fg=FG, font=font(12, "semibold")).pack(side="left")
            principal = badge == "Principal"
            self._badge(top, badge, MINT if principal else MUTED, "#10261e" if principal else CHIP).pack(
                side="left", padx=(px(10), 0)
            )
            st = tk.Frame(b, bg=CARD)
            st.pack(fill="x", pady=(px(8), 0))
            dot = Dot(st, bg=CARD, s=panel.s)
            dot.pack(side="left", padx=(0, px(8)))
            state = tk.Label(st, bg=CARD, fg=MUTED, font=font(9), anchor="w", justify="left", wraplength=inner - px(20))
            state.pack(side="left", fill="x", expand=True)
            tk.Label(
                b, text=help_text, bg=CARD, fg=MUTED, font=font(9), anchor="w", justify="left", wraplength=inner,
            ).pack(fill="x", pady=(px(10), px(12)))
            row = tk.Frame(b, bg=CARD)
            row.pack(fill="x")
            box, entry = field(row, CARD, panel.s, show="•")
            box.pack(side="left", fill="x", expand=True)
            entry.bind("<Return>", lambda e, n=name: self._save(n))
            Pill(row, "Guardar", lambda n=name: self._save(n), bg=CARD, kind="primary", s=panel.s, size=9).pack(
                side="left", padx=(px(10), 0)
            )
            Pill(b, "Conseguir una clave  ↗", lambda u=url: webbrowser.open(u), bg=CARD, kind="ghost", s=panel.s,
                 size=9).pack(anchor="w", pady=(px(12), 0))
            self.rows[name] = {"entry": entry, "state": state, "dot": dot, "mod": mod, "saved_at": 0.0}

        foot = tk.Frame(w, bg=PANEL_BG)
        foot.pack(fill="x", padx=px(Panel.MARGIN), pady=(px(18), px(20)))
        Pill(foot, "Listo", self.close, bg=PANEL_BG, kind="default", s=panel.s, size=10).pack(side="right")

        dark_titlebar(w, PANEL_BG)
        w.update_idletasks()
        width = px(Panel.WIDTH)
        w.geometry(f"{width}x{px(500)}")
        w.after(60, self._place)
        w.after(250, self._place)
        w.after(700, self._place)
        self.update()

    def _badge(self, parent, text, fg, bg) -> tk.Canvas:
        f = tkfont.Font(font=font(8, "semibold"))
        px = self.panel.px
        cw, ch = f.measure(text) + px(16), f.metrics("linespace") + px(6)
        c = tk.Canvas(parent, width=cw, height=ch, bg=CARD, highlightthickness=0, bd=0)
        c._img = rounded(cw, ch, ch // 2, bg, CARD)
        c.create_image(0, 0, image=c._img, anchor="nw")
        c.create_text(cw / 2, ch / 2, text=text, fill=fg, font=font(8, "semibold"))
        return c

    def _place(self) -> None:
        w = self.win
        w.update_idletasks()
        width, height = self.panel.px(Panel.WIDTH), w.winfo_reqheight()
        if w.winfo_viewable():  # ya colocada: solo ajustar el alto
            w.geometry(f"{width}x{height}")
            return
        pw = self.panel.win
        if pw is not None and pw.winfo_viewable():
            x = pw.winfo_rootx() + (pw.winfo_width() - width) // 2
            y = pw.winfo_rooty() + self.panel.px(60)
        else:
            x = (w.winfo_screenwidth() - width) // 2
            y = (w.winfo_screenheight() - height) // 2
        w.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")
        if not w.winfo_viewable():
            w.deiconify()
            w.lift()
            w.focus_force()
            self.rows["gemini"]["entry"].focus_set()

    def alive(self) -> bool:
        return self.win is not None and self.win.winfo_exists()

    def show(self) -> None:
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def close(self) -> None:
        if self.alive():
            self.win.destroy()
        self.win = None

    def _save(self, name: str) -> None:
        r = self.rows[name]
        value = r["entry"].get().strip()
        if not value:
            return
        try:
            self.app.set_api_key(name, value)
        except Exception as e:  # noqa: BLE001 - p. ej. Linux sin GNOME Keyring ni KWallet
            log.exception("No pude guardar la clave")
            r["dot"].set(REC)
            r["state"].configure(text=f"No pude guardarla en {KEYSTORE}: {type(e).__name__}", fg=FG)
            r["error_until"] = time.time() + 8
            return
        r["entry"].delete(0, "end")
        r["saved_at"] = time.time()
        self.update()

    def update(self) -> None:
        if not self.alive():
            return
        statuses = {"gemini": self.app.gemini_status, "groq": self.app.groq_status}
        for name, r in self.rows.items():
            if time.time() < r.get("error_until", 0):
                continue
            has = bool(r["mod"].key())
            ok, text = statuses[name]
            if not has:
                color, msg = FAINT, "Sin clave todavía."
            elif ok is None or time.time() - r["saved_at"] < 1.5:
                color, msg = AMBER, "Guardada. Comprobando…"
            elif ok:
                color, msg = MINT, f"Funciona · {text}"
            else:
                color, msg = REC, f"Guardada, pero falla: {text}"
            r["dot"].set(color)
            r["state"].configure(text=msg, fg=FG if ok and has else MUTED)
