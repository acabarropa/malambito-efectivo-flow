"""Piezas de interfaz modernas para Tk: tarjetas redondeadas, botones píldora, interruptores.

Tk no suaviza los bordes al dibujar, así que las formas redondeadas se pintan con
Pillow a 3x y se reducen: esquinas limpias, sin dientes de sierra.
"""
from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont

from PIL import Image, ImageDraw, ImageTk

from .plataforma import WINDOWS
from .theme import CHIP, CHIP_HI, FG, FIELD, LINE, MINT, OFF, REC, font

_SS = 3  # sobremuestreo
_img_cache: dict = {}


def _rgb(color: str) -> tuple:
    color = color.lstrip("#")
    return tuple(int(color[i : i + 2], 16) for i in (0, 2, 4))


def rounded(w: int, h: int, r: int, fill: str, bg: str, outline: str | None = None, width: int = 1):
    """Imagen de un rectángulo redondeado suavizado (con caché)."""
    w, h = max(2, int(w)), max(2, int(h))
    key = (w, h, r, fill, bg, outline, width)
    img = _img_cache.get(key)
    if img is None:
        big = Image.new("RGB", (w * _SS, h * _SS), _rgb(bg))
        d = ImageDraw.Draw(big)
        d.rounded_rectangle(
            (0, 0, w * _SS - 1, h * _SS - 1), radius=min(r, h // 2, w // 2) * _SS, fill=_rgb(fill),
            outline=_rgb(outline) if outline else None, width=width * _SS if outline else 0,
        )
        img = ImageTk.PhotoImage(big.resize((w, h), Image.LANCZOS))
        if len(_img_cache) > 400:
            _img_cache.clear()
        _img_cache[key] = img
    return img


def dark_titlebar(win: tk.Misc, caption: str) -> None:
    """Barra de título oscura (Windows 10/11) y del mismo color que la ventana (Windows 11)."""
    if not WINDOWS:
        return
    import ctypes

    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        dwm = ctypes.windll.dwmapi
        on = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), ctypes.sizeof(on))  # modo oscuro
        r, g, b = _rgb(caption)
        color = ctypes.c_int(r | (g << 8) | (b << 16))
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(color), ctypes.sizeof(color))  # color de la barra
        dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(color), ctypes.sizeof(color))  # color del borde
    except Exception:  # noqa: BLE001
        pass


class Card(tk.Canvas):
    """Tarjeta redondeada. Mete tus widgets en `card.body` (con pack/grid)."""

    def __init__(self, parent, bg: str, fill: str, radius: int = 14, pad: int = 16, outline: str | None = LINE,
                 padx: int | None = None, pady: int | None = None):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, height=10, width=10)
        self.fill, self.outer, self.radius, self.outline = fill, bg, radius, outline
        self.padx = pad if padx is None else padx
        self.pady = pad if pady is None else pady
        self.body = tk.Frame(self, bg=fill)
        self._bgimg = self.create_image(0, 0, anchor="nw")
        self._win = self.create_window(self.padx, self.pady, window=self.body, anchor="nw")
        self._size = (0, 0)
        self.bind("<Configure>", self._relayout)
        self.body.bind("<Configure>", self._relayout)

    def _relayout(self, _e=None) -> None:
        w = self.winfo_width()
        if w <= 1:
            return
        self.itemconfigure(self._win, width=w - 2 * self.padx)
        h = self.body.winfo_reqheight() + 2 * self.pady
        if int(self.cget("height")) != h:
            self.configure(height=h)
        if self._size != (w, h):
            self._size = (w, h)
            self.itemconfigure(self._bgimg, image=rounded(w, h, self.radius, self.fill, self.outer, self.outline))

    def set_fill(self, fill: str, outline: str | None = None) -> None:
        self.fill, self.outline = fill, outline
        self.body.configure(bg=fill)
        self._size = (0, 0)
        self._relayout()


class Pill(tk.Canvas):
    """Botón con forma de píldora. kind: default | primary | danger | ghost."""

    STYLES = {
        "default": (CHIP, CHIP_HI, FG, None),
        "primary": (MINT, "#6cf0c0", "#04140e", None),
        "danger": (CHIP, "#3a1d22", REC, None),
        "ghost": (None, CHIP, FG, LINE),
    }

    def __init__(self, parent, text: str, command, bg: str, kind: str = "default", s: float = 1.0,
                 size: int = 10, icon: str | None = None):
        self.s, self.bgc, self.kind = s, bg, kind
        self.text = (icon + "  " if icon else "") + text
        self.fnt = font(size, "medium")
        f = tkfont.Font(font=self.fnt)
        self.w = f.measure(self.text) + int(28 * s)
        self.h = f.metrics("linespace") + int(14 * s)
        super().__init__(parent, width=self.w, height=self.h, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.command = command
        self._draw(False)
        self.bind("<Enter>", lambda e: self._draw(True))
        self.bind("<Leave>", lambda e: self._draw(False))
        self.bind("<Button-1>", lambda e: self.command())

    def _draw(self, hover: bool) -> None:
        base, hi, fg, outline = self.STYLES[self.kind]
        fill = hi if hover else (base or self.bgc)
        self.delete("all")
        self._img = rounded(self.w, self.h, self.h // 2, fill, self.bgc, outline if not hover else None)
        self.create_image(0, 0, image=self._img, anchor="nw")
        self.create_text(self.w / 2, self.h / 2, text=self.text, fill=fg, font=self.fnt)

    def set_text(self, text: str) -> None:
        self.text = text
        self._draw(False)


class Switch(tk.Canvas):
    def __init__(self, parent, bg: str, command, s: float = 1.0, w: int = 46, h: int = 26):
        self.W, self.H, self.bgc = int(w * s), int(h * s), bg
        super().__init__(parent, width=self.W, height=self.H, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.on = None
        self.bind("<Button-1>", lambda e: command())

    def set(self, on: bool) -> None:
        if on == self.on:
            return
        self.on = on
        key = ("switch", self.W, self.H, on, self.bgc)
        img = _img_cache.get(key)
        if img is None:
            W, H = self.W * _SS, self.H * _SS
            big = Image.new("RGB", (W, H), _rgb(self.bgc))
            d = ImageDraw.Draw(big)
            d.rounded_rectangle((0, 0, W - 1, H - 1), radius=H // 2, fill=_rgb(MINT if on else OFF))
            pad = int(H * 0.12)
            kx = W - H + pad if on else pad
            d.ellipse((kx, pad, kx + H - 2 * pad, H - pad), fill=(255, 255, 255))
            img = ImageTk.PhotoImage(big.resize((self.W, self.H), Image.LANCZOS))
            _img_cache[key] = img
        self._img = img
        self.delete("all")
        self.create_image(0, 0, image=img, anchor="nw")


class Dot(tk.Canvas):
    def __init__(self, parent, bg: str, s: float = 1.0, d: int = 8):
        self.D, self.bgc = int(d * s), bg
        super().__init__(parent, width=self.D, height=self.D, bg=bg, highlightthickness=0, bd=0)
        self.color = None

    def set(self, color: str) -> None:
        if color == self.color:
            return
        self.color = color
        self._img = rounded(self.D, self.D, self.D // 2, color, self.bgc)
        self.delete("all")
        self.create_image(0, 0, image=self._img, anchor="nw")


def field(parent, bg: str, s: float, show: str | None = None, size: int = 10) -> tuple[Card, tk.Entry]:
    """Campo de texto redondeado. Devuelve (contenedor, entry)."""
    box = Card(parent, bg=bg, fill=FIELD, radius=int(10 * s), padx=int(12 * s), pady=int(8 * s), outline=LINE)
    e = tk.Entry(
        box.body, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", bd=0, font=font(size),
        highlightthickness=0, show=show or "",
    )
    e.pack(fill="x")
    e.bind("<FocusIn>", lambda _e: box.set_fill(FIELD, MINT))
    e.bind("<FocusOut>", lambda _e: box.set_fill(FIELD, LINE))
    return box, e


def work_area_height(win: tk.Misc) -> int:
    """Alto útil de la pantalla (sin la barra de tareas), en píxeles."""
    if not WINDOWS:
        return win.winfo_screenheight() - 64  # sitio para la barra del escritorio
    import ctypes
    from ctypes import wintypes

    r = wintypes.RECT()
    try:
        ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0)
        return r.bottom - r.top
    except Exception:  # noqa: BLE001
        return 1000


class ScrollArea(tk.Canvas):
    """Contenido con scroll por rueda del ratón (sin barra visible). Usa `area.body`."""

    def __init__(self, parent, bg: str):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0)
        self.body = tk.Frame(self, bg=bg)
        self._win = self.create_window(0, 0, window=self.body, anchor="nw")
        self.bind("<Configure>", lambda e: self.itemconfigure(self._win, width=e.width))
        self.body.bind("<Configure>", lambda e: self.configure(scrollregion=(0, 0, e.width, e.height)))
        # X11 manda la rueda como los botones 4 y 5.
        events = ("<MouseWheel>",) if WINDOWS else ("<MouseWheel>", "<Button-4>", "<Button-5>")
        self.bind("<Enter>", lambda e: [self.bind_all(ev, self._wheel) for ev in events])
        self.bind("<Leave>", lambda e: [self.unbind_all(ev) for ev in events])

    def _wheel(self, e) -> None:
        if self.body.winfo_reqheight() > self.winfo_height():
            steps = {4: -1, 5: 1}.get(e.num) or int(-e.delta / 120)
            self.yview_scroll(steps * 3, "units")
