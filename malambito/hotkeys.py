"""Teclado global: qué teclas sirven para dictar y qué lector usa cada sistema.

Todos los lectores llaman a handler(is_down, vk, nombre) con los mismos códigos
(los virtuales de Windows), así el resto de la app no sabe en qué sistema está.
Todos leen la tecla física: no dependen del idioma del teclado.
"""
from __future__ import annotations

import logging

from .plataforma import WINDOWS, wayland

log = logging.getLogger(__name__)

# Teclas que se pueden usar para dictar (nombre en config → código virtual).
HOLD_KEYS = {
    "alt gr": 0xA5,  # Alt derecho
    "right alt": 0xA5,
    "right ctrl": 0xA3,
    "right shift": 0xA1,
    "caps lock": 0x14,
    "f9": 0x78,
}
MODIFIER_VKS = {0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C, 0x14}
VK_NAMES = {
    0xA5: "alt gr", 0xA4: "alt", 0xA2: "ctrl", 0xA3: "right ctrl", 0xA0: "shift", 0xA1: "right shift",
    0x5B: "windows", 0x5C: "windows", 0x14: "caps lock", 0x20: "space", 0x0D: "enter", 0x08: "backspace",
    0x09: "tab", 0x1B: "esc",
}


class Keyboard:
    """Prueba los lectores del sistema por orden y se queda con el primero que funcione."""

    def __init__(self, handler) -> None:
        self._handler = handler
        self._reader = None
        self.error = ""  # para el panel, si no se puede leer el teclado

    def _candidates(self) -> list:
        if WINDOWS:
            from .hotkeys_win import KeyHook, RawKeys

            return [RawKeys, KeyHook]
        from .hotkeys_linux import EvdevKeys, X11Keys

        return [EvdevKeys] if wayland() else [X11Keys, EvdevKeys]

    @property
    def active(self) -> bool:
        return self._reader is not None and self._reader.active

    def start(self) -> None:
        if self.active:
            return
        errors = []
        for cls in [type(self._reader)] if self._reader else self._candidates():
            reader = self._reader or cls(self._handler)
            try:
                reader.start()
            except Exception as e:  # noqa: BLE001
                errors.append(str(e))
                log.warning("%s no sirve aquí: %s", cls.__name__, e)
                continue
            self._reader, self.error = reader, ""
            return
        self.error = errors[-1] if errors else "no puedo leer el teclado"

    def stop(self) -> None:
        if self._reader:
            self._reader.stop()
