"""La pastilla flotante: solo aparece mientras graba, procesa o hay un error.

No roba el foco (WS_EX_NOACTIVATE en Windows, override-redirect en Linux), así el texto se pega en la
app donde estabas escribiendo.
"""
from __future__ import annotations

import math
import time
import tkinter as tk

from .plataforma import WINDOWS
from .theme import AMBER, BG, FG, MINT, MUTED, REC, font, scale

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
HWND_TOPMOST = -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10

KEY = "#ff00fe"  # color que Windows vuelve transparente

LABELS = {
    "transcribiendo": "transcribiendo…",
    "limpiando": "limpiando…",
    "pegando": "pegando…",
}


class Pill:
    def __init__(self, root: tk.Tk, level_fn) -> None:
        self.root = root
        self.level_fn = level_fn
        self.s = scale(root)
        self.W, self.H = int(250 * self.s), int(46 * self.s)
        self.mode: str | None = None
        self.message = ""
        self.t0 = 0.0
        self.hide_at = 0.0
        self.levels = [0.0] * 18
        self.visible = False

        win = tk.Toplevel(root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        # X11 no tiene color transparente: allí la pastilla es un rectángulo.
        backdrop = KEY if WINDOWS else BG
        win.configure(bg=backdrop)
        if WINDOWS:
            win.attributes("-transparentcolor", KEY)
        self.cv = tk.Canvas(win, width=self.W, height=self.H, bg=backdrop, highlightthickness=0)
        self.cv.pack()
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        win.geometry(f"{self.W}x{self.H}+{(sw - self.W) // 2}+{sh - self.H - int(96 * self.s)}")
        win.update_idletasks()
        self.win = win

        if WINDOWS:
            import ctypes

            self.u32 = u32 = ctypes.windll.user32
            self.hwnd = u32.GetParent(win.winfo_id()) or win.winfo_id()
            style = u32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
            u32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        self._ticking = False
        self._show(False)

    # ---------- API (llamar desde el hilo de Tk) ----------
    def set_state(self, mode: str | None, message: str = "", hold: float = 0.0) -> None:
        if mode != self.mode or mode in ("error", "info"):
            self.t0 = time.time()
        self.mode = mode
        self.message = message
        self.hide_at = time.time() + hold if hold else 0.0
        self._show(mode is not None)
        if mode is not None and not self._ticking:
            self._ticking = True
            self._tick()

    # ---------- internos ----------
    def _show(self, on: bool) -> None:
        self.visible = on
        if not WINDOWS:
            if on:
                self.win.deiconify()
                self.win.lift()
            else:
                self.win.withdraw()
            return
        u32 = self.u32
        if on:
            u32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
            u32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
        else:
            u32.ShowWindow(self.hwnd, SW_HIDE)

    def _pill(self, outline: str) -> None:
        c, w, h, r = self.cv, self.W, self.H, self.H // 2
        if not WINDOWS:
            c.create_rectangle(0, 0, w - 1, h - 1, outline=outline)
            return
        c.create_oval(1, 1, 2 * r - 1, h - 1, fill=BG, outline=BG)
        c.create_oval(w - 2 * r + 1, 1, w - 1, h - 1, fill=BG, outline=BG)
        c.create_rectangle(r, 1, w - r, h - 1, fill=BG, outline=BG)
        c.create_arc(1, 1, 2 * r - 1, h - 1, start=90, extent=180, style="arc", outline=outline)
        c.create_arc(w - 2 * r + 1, 1, w - 1, h - 1, start=-90, extent=180, style="arc", outline=outline)
        c.create_line(r, 1, w - r, 1, fill=outline)
        c.create_line(r, h - 1, w - r, h - 1, fill=outline)

    def _tick(self) -> None:
        # Solo anima mientras se ve; escondida no gasta CPU.
        try:
            self._draw()
        finally:
            if self.visible:
                self.root.after(33, self._tick)
            else:
                self._ticking = False

    def _draw(self) -> None:
        if self.hide_at and time.time() >= self.hide_at:
            self.set_state(None)
        if not self.visible or self.mode is None:
            return
        c, now, s = self.cv, time.time(), self.s
        c.delete("all")
        mid = self.H / 2
        fnt = font(10)

        if self.mode == "grabando":
            self._pill("#3a2026")
            pulse = 0.6 + 0.4 * math.sin(now * 6)
            rad = (4 + 1.5 * pulse) * s
            c.create_oval(22 * s - rad, mid - rad, 22 * s + rad, mid + rad, fill=REC, outline=REC)
            self.levels = self.levels[1:] + [min(1.0, self.level_fn() * 14)]
            x = 40 * s
            for lv in self.levels:
                bh = (3 + lv * 24) * s
                c.create_rectangle(x, mid - bh / 2, x + 4 * s, mid + bh / 2, fill=FG, outline="")
                x += 8 * s
            secs = int(now - self.t0)
            c.create_text(self.W - 26 * s, mid, text=f"{secs // 60}:{secs % 60:02d}", fill=MUTED, font=fnt)
            return

        if self.mode in LABELS:
            self._pill("#2a2a30")
            color = MINT if self.mode in ("limpiando", "pegando") else AMBER
            for i in range(3):
                dy = 4 * s * math.sin(now * 7 - i * 0.7)
                cx = (24 + i * 11) * s
                r = 3 * s
                c.create_oval(cx - r, mid - r + dy, cx + r, mid + r + dy, fill=color, outline="")
            c.create_text(66 * s, mid, text=LABELS[self.mode], fill=FG, font=fnt, anchor="w")
            return

        if self.mode in ("error", "info"):
            color = REC if self.mode == "error" else MINT
            self._pill(color)
            text = self.message if len(self.message) <= 34 else self.message[:33] + "…"
            c.create_text(self.W / 2, mid, text=text, fill=FG, font=fnt)
