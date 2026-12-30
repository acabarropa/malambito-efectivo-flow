"""Pulsar Ctrl+V en Linux: XTest en X11, un teclado virtual (uinput) en Wayland."""
from __future__ import annotations

import fcntl
import os
import struct
import threading
import time

from . import hotkeys_linux
from .plataforma import wayland

KEY_LEFTCTRL, KEY_LEFTSHIFT, KEY_V = 29, 42, 47
UI_SET_EVBIT, UI_SET_KEYBIT, UI_DEV_CREATE = 0x40045564, 0x40045565, 0x5501

_lock = threading.Lock()
_uinput: int | None = None
_display = None


def _x():
    global _display
    if _display is None:
        from Xlib import display

        _display = display.Display()
    return _display


def _virtual_keyboard() -> int:
    global _uinput
    if _uinput is None:
        try:
            fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        except OSError as e:
            raise RuntimeError("sin permiso para pegar: ejecuta ./instalar.sh (el texto está en el portapapeles)") from e
        fcntl.ioctl(fd, UI_SET_EVBIT, 1)
        for code in range(1, 128):  # un teclado completo, para que el escritorio lo acepte
            fcntl.ioctl(fd, UI_SET_KEYBIT, code)
        name = hotkeys_linux.VIRTUAL_NAME.encode()
        os.write(fd, struct.pack("80sHHHHI256i", name, 3, 0x1, 0x1, 1, 0, *([0] * 256)))
        fcntl.ioctl(fd, UI_DEV_CREATE)
        time.sleep(0.5)  # el escritorio tarda un poco en verlo
        _uinput = fd
    return _uinput


def _uinput_key(fd: int, code: int, down: bool) -> None:
    ev = struct.Struct("llHHi")
    os.write(fd, ev.pack(0, 0, 1, code, int(down)) + ev.pack(0, 0, 0, 0, 0))
    time.sleep(0.005)


def wait_modifiers_released(timeout: float = 1.5) -> None:
    end = time.time() + timeout
    while time.time() < end:
        if wayland():
            pressed = bool(hotkeys_linux.held)
        else:
            from Xlib import X

            mask = _x().screen().root.query_pointer().mask
            pressed = bool(mask & (X.ShiftMask | X.ControlMask | X.Mod1Mask | X.Mod4Mask | X.Mod5Mask))
        if not pressed:
            return
        time.sleep(0.02)


def ctrl_v(shift: bool = False) -> None:
    """Ctrl+V, o Ctrl+Mayús+V para terminales."""
    with _lock:
        if wayland():
            fd = _virtual_keyboard()
            keys = [KEY_LEFTCTRL, *([KEY_LEFTSHIFT] if shift else []), KEY_V]

            def press(code: int, down: bool) -> None:
                _uinput_key(fd, code, down)
        else:
            from Xlib import XK, X
            from Xlib.ext import xtest

            d = _x()
            names = ["Control_L", *(["Shift_L"] if shift else []), "v"]
            keys = [d.keysym_to_keycode(XK.string_to_keysym(n)) for n in names]

            def press(code: int, down: bool) -> None:
                xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, code)
                d.sync()

        for code in keys:
            press(code, True)
        for code in reversed(keys):
            press(code, False)
