"""Colores, tipografía y escala compartidos por la pastilla y el panel."""
import tkinter as tk
import tkinter.font as tkfont

from .plataforma import WINDOWS

# Paleta (oscura, con acento menta)
BG = "#141417"          # pastilla
PANEL_BG = "#0b0b0e"    # fondo de las ventanas
CARD = "#15151a"        # tarjetas
CARD_HI = "#1c1c23"     # tarjeta resaltada / hover
LINE = "#25252d"        # bordes finos
CHIP = "#23232b"        # botones y chips
CHIP_HI = "#2e2e38"
FIELD = "#0f0f13"       # campos de texto
FG = "#f4f4f6"
MUTED = "#8b8b96"
FAINT = "#5c5c66"
REC = "#ff4d5e"
MINT = "#3ee6a8"
MINT_DIM = "#123d2f"
AMBER = "#f5b942"
OFF = "#3a3a44"

_fonts: dict = {}


def font(size: int, weight: str = "regular") -> tuple:
    """Inter si está instalada; si no, la fuente del sistema."""
    if not _fonts:
        try:
            fams = set(tkfont.families())
        except tk.TclError:
            fams = set()
        if "Inter" in fams:
            _fonts.update(regular="Inter", medium="Inter Medium", semibold="Inter SemiBold", bold="Inter SemiBold")
        elif "Segoe UI Variable Text" in fams:
            _fonts.update(
                regular="Segoe UI Variable Text", medium="Segoe UI Variable Text Semibold",
                semibold="Segoe UI Variable Display Semib", bold="Segoe UI Variable Display Semib",
            )
        elif not WINDOWS:
            _fonts["regular"] = next((f for f in ("Ubuntu", "Cantarell", "Noto Sans", "DejaVu Sans") if f in fams), "sans-serif")
        else:
            _fonts.update(regular="Segoe UI", medium="Segoe UI Semibold", semibold="Segoe UI Semibold", bold="Segoe UI Bold")
    family = _fonts.get(weight, _fonts["regular"])
    if not WINDOWS and weight != "regular" and family == _fonts["regular"]:
        return (family, size, "bold")
    return (family, size)


def scale(root: tk.Misc) -> float:
    """Factor de escala de la pantalla (1.0 = 100 %, 1.5 = 150 %)."""
    try:
        return max(1.0, root.winfo_fpixels("1i") / 96.0)
    except tk.TclError:
        return 1.0
