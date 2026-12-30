"""Icono de malambitoefectivoflow: una pastilla oscura con barras de onda de voz."""
from __future__ import annotations

from PIL import Image, ImageDraw

from . import config as cfgmod
from .plataforma import WINDOWS

ICON_PATH = cfgmod.APP_DIR / "assets" / "malambito.ico"
MINT = (62, 230, 168, 255)
GRAY = (120, 120, 130, 255)
DARK = (20, 20, 23, 255)
BARS = (10, 22, 34, 18, 28, 12)


def make_icon(size: int = 64, paused: bool = False) -> Image.Image:
    # Se dibuja a 4x y se reduce para que los bordes salgan suaves.
    big = size * 4
    s = big / 64
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((2 * s, 10 * s, 62 * s, 54 * s), radius=22 * s, fill=DARK)
    color = GRAY if paused else MINT
    bar_w, gap = 4.6 * s, 7.4 * s
    x0 = 32 * s - (len(BARS) * gap - (gap - bar_w)) / 2
    for i, h in enumerate(BARS):
        x = x0 + i * gap
        d.rounded_rectangle((x, 32 * s - h * s / 2, x + bar_w, 32 * s + h * s / 2), radius=bar_w / 2, fill=color)
    return img.resize((size, size), Image.LANCZOS)


def set_window_icon(win) -> None:
    """Icono de la ventana (.ico en Windows; en Linux Tk no lo entiende y va como imagen)."""
    if WINDOWS:
        try:
            win.iconbitmap(ensure_ico())
        except Exception:  # noqa: BLE001
            pass
        return
    from PIL import ImageTk

    win._icon = ImageTk.PhotoImage(make_icon(64))
    win.iconphoto(False, win._icon)


def ensure_ico() -> str:
    if not ICON_PATH.exists():
        ICON_PATH.parent.mkdir(parents=True, exist_ok=True)
        make_icon(256).save(
            ICON_PATH, sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
        )
    return str(ICON_PATH)
