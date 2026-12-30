"""Mete el texto donde esté el cursor: portapapeles + Ctrl+V."""
from __future__ import annotations

import time

import pyperclip

from .plataforma import WINDOWS

if WINDOWS:
    from . import paste_win as keys
else:
    from . import paste_linux as keys


def paste_text(text: str, cfg: dict) -> None:
    if not text or cfg.get("pegado") == "nada":  # "nada": solo queda en el historial
        return
    if cfg.get("espacio_final", True) and not text.endswith(("\n", " ")):
        text += " "
    keys.wait_modifiers_released()
    if cfg.get("pegado") == "escribir" and hasattr(keys, "type_text"):
        keys.type_text(text)
        return
    try:
        previous = pyperclip.paste()
    except pyperclip.PyperclipException:
        previous = None
    pyperclip.copy(text)
    time.sleep(0.05)
    keys.ctrl_v(shift=cfg.get("pegado") == "terminal")
    # Da tiempo a que la app lea el portapapeles antes de devolver lo que había.
    time.sleep(0.4)
    if previous is not None:
        try:
            pyperclip.copy(previous)
        except pyperclip.PyperclipException:
            pass
