"""Pulsar Ctrl+V y escribir en Windows (SendInput)."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time

u32 = ctypes.windll.user32

VK_SHIFT, VK_CONTROL, VK_V = 0x10, 0x11, 0x56
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x2, 0x4
INPUT_KEYBOARD = 1
# Shift, Ctrl, Alt (incluido Alt Gr) y Windows
HELD_MODIFIERS = (0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]

    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def _send(*inputs: KEYBDINPUT) -> None:
    arr = (INPUT * len(inputs))()
    for i, ki in enumerate(inputs):
        arr[i].type = INPUT_KEYBOARD
        arr[i].ki = ki
    u32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def wait_modifiers_released(timeout: float = 1.5) -> None:
    end = time.time() + timeout
    while time.time() < end:
        if not any(u32.GetAsyncKeyState(vk) & 0x8000 for vk in HELD_MODIFIERS):
            return
        time.sleep(0.02)


def ctrl_v(shift: bool = False) -> None:
    keys = [VK_CONTROL, *([VK_SHIFT] if shift else []), VK_V]
    _send(
        *(KEYBDINPUT(vk, 0, 0, 0, 0) for vk in keys),
        *(KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP, 0, 0) for vk in reversed(keys)),
    )


def type_text(text: str) -> None:
    for ch in text.replace("\n", "\r"):
        code = ord(ch)
        _send(KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, 0), KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0))
        time.sleep(0.002)
