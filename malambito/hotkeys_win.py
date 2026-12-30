"""Teclado en Windows: Raw Input y, de respaldo, un gancho.

Gancho de teclado de bajo nivel con la API de Windows (sin la librería `keyboard`).

La librería `keyboard` no ve cuándo se pulsa Alt Gr en teclados español/latinoamericano
(solo cuándo se suelta), así que usamos WH_KEYBOARD_LL directamente. El gancho solo
apunta el evento en una cola y vuelve enseguida; el trabajo se hace en otro hilo para
que el teclado nunca se frene.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import logging
import queue
import threading

from .hotkeys import VK_NAMES

log = logging.getLogger(__name__)

u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32

WH_KEYBOARD_LL = 13
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP, WM_QUIT = 0x100, 0x101, 0x104, 0x105, 0x12


def vk_name(vk: int, scan: int = 0) -> str:
    if vk in VK_NAMES:
        return VK_NAMES[vk]
    if 0x70 <= vk <= 0x87:
        return f"f{vk - 0x6F}"
    buf = ctypes.create_unicode_buffer(64)
    if u32.GetKeyNameTextW(scan << 16, buf, 64):
        return buf.value.lower()
    return f"tecla 0x{vk:02x}"


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wt.DWORD),
        ("scanCode", wt.DWORD),
        ("flags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)
u32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
u32.CallNextHookEx.restype = ctypes.c_ssize_t
u32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
u32.SetWindowsHookExW.restype = wt.HHOOK
u32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]


class KeyHook:
    """Llama a handler(is_down: bool, vk: int, name: str) por cada tecla, desde un hilo propio."""

    def __init__(self, handler) -> None:
        self.handler = handler
        self._events: queue.Queue = queue.Queue()
        self._thread_id = None
        self._ok = False
        self._hook_thread: threading.Thread | None = None
        self._proc = HOOKPROC(self._callback)  # guardar la referencia o el GC la borra
        threading.Thread(target=self._dispatch, daemon=True, name="teclas").start()

    @property
    def active(self) -> bool:
        return self._hook_thread is not None and self._hook_thread.is_alive()

    def start(self) -> None:
        if self.active:
            return
        ready = threading.Event()
        self._hook_thread = threading.Thread(target=self._loop, args=(ready,), daemon=True, name="gancho")
        self._hook_thread.start()
        ready.wait(2)
        if not self._ok:
            raise OSError("no se pudo instalar el gancho de teclado")

    def stop(self) -> None:
        if self.active and self._thread_id:
            u32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._hook_thread.join(2)
        self._hook_thread = None
        self._thread_id = None

    def _loop(self, ready: threading.Event) -> None:
        self._thread_id = k32.GetCurrentThreadId()
        hook = u32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, None, 0)
        self._ok = bool(hook)
        ready.set()
        if not hook:
            log.error("No se pudo instalar el gancho de teclado")
            return
        log.info("Gancho de teclado activo")
        msg = wt.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        u32.UnhookWindowsHookEx(hook)
        log.info("Gancho de teclado quitado")

    def _callback(self, code, wparam, lparam):
        if code == 0:
            k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            if wparam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                self._events.put((True, k.vkCode, k.scanCode))
            elif wparam in (WM_KEYUP, WM_SYSKEYUP):
                self._events.put((False, k.vkCode, k.scanCode))
        return u32.CallNextHookEx(None, code, wparam, lparam)

    def _dispatch(self) -> None:
        while True:
            is_down, vk, scan = self._events.get()
            try:
                self.handler(is_down, vk, vk_name(vk, scan))
            except Exception:  # noqa: BLE001
                log.exception("Error manejando una tecla")


# ---------------------------------------------------------------------------
# Raw Input: lee el código físico de la tecla (scancode + bit E0), así que no
# depende de la distribución del teclado (español, inglés, alemán…) y, a
# diferencia del gancho WH_KEYBOARD_LL, Windows no puede quitarlo en silencio
# si Python tarda en responder.
# ---------------------------------------------------------------------------
WM_INPUT, WM_CLOSE, WM_DESTROY = 0xFF, 0x10, 0x2
RID_INPUT, RIM_TYPEKEYBOARD = 0x10000003, 1
RIDEV_INPUTSINK, RIDEV_REMOVE = 0x100, 0x1
RI_KEY_BREAK, RI_KEY_E0 = 0x1, 0x2
HWND_MESSAGE = wt.HWND(-3)

# (scancode, ¿E0?) → código virtual izquierda/derecha que usa el resto de la app.
_SCAN_VK = {
    (0x1D, False): 0xA2, (0x1D, True): 0xA3,  # Ctrl izq / der
    (0x38, False): 0xA4, (0x38, True): 0xA5,  # Alt / Alt Gr
    (0x2A, False): 0xA0, (0x36, False): 0xA1,  # Shift izq / der
    (0x5B, True): 0x5B, (0x5C, True): 0x5C,   # Windows
    (0x3A, False): 0x14,                       # Bloq Mayús
}

WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
        ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
    ]


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", wt.USHORT), ("usUsage", wt.USHORT), ("dwFlags", wt.DWORD), ("hwndTarget", wt.HWND)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", wt.DWORD), ("dwSize", wt.DWORD), ("hDevice", wt.HANDLE), ("wParam", wt.WPARAM)]


class RAWKEYBOARD(ctypes.Structure):
    _fields_ = [
        ("MakeCode", wt.USHORT), ("Flags", wt.USHORT), ("Reserved", wt.USHORT),
        ("VKey", wt.USHORT), ("Message", wt.UINT), ("ExtraInformation", wt.ULONG),
    ]


class RAWINPUT(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("keyboard", RAWKEYBOARD)]


u32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
u32.DefWindowProcW.restype = ctypes.c_ssize_t
u32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
u32.CreateWindowExW.restype = wt.HWND
u32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
u32.RegisterClassW.restype = wt.ATOM
u32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wt.UINT, wt.UINT]
u32.GetRawInputData.argtypes = [wt.HANDLE, wt.UINT, wt.LPVOID, ctypes.POINTER(wt.UINT), wt.UINT]
u32.GetRawInputData.restype = wt.UINT
u32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
k32.GetModuleHandleW.restype = wt.HMODULE


def _key_name(vk: int, scan: int, e0: bool) -> str:
    if vk in VK_NAMES:
        return VK_NAMES[vk]
    if 0x70 <= vk <= 0x87:
        return f"f{vk - 0x6F}"
    buf = ctypes.create_unicode_buffer(64)
    if u32.GetKeyNameTextW((scan << 16) | (1 << 24 if e0 else 0), buf, 64):
        return buf.value.lower()
    return f"tecla 0x{vk:02x}"


class RawKeys:
    """Misma interfaz que KeyHook, pero con Raw Input (ventana invisible solo-mensajes)."""

    _CLASS = "malambitoRawKeys"

    def __init__(self, handler) -> None:
        self.handler = handler
        self._events: queue.Queue = queue.Queue()
        self._hwnd = None
        self._thread: threading.Thread | None = None
        self._ok = False
        self._proc = WNDPROC(self._wndproc)
        self._buf = ctypes.create_string_buffer(256)
        threading.Thread(target=self._dispatch, daemon=True, name="teclas").start()

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.active:
            return
        ready = threading.Event()
        self._thread = threading.Thread(target=self._loop, args=(ready,), daemon=True, name="rawinput")
        self._thread.start()
        ready.wait(2)
        if not self._ok:
            raise OSError("no se pudo activar Raw Input")

    def stop(self) -> None:
        if self.active and self._hwnd:
            u32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)
            self._thread.join(2)
        self._thread = None
        self._hwnd = None

    def _loop(self, ready: threading.Event) -> None:
        hinst = k32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinst
        wc.lpszClassName = self._CLASS
        u32.RegisterClassW(ctypes.byref(wc))  # falla sin problema si ya estaba registrada
        self._hwnd = u32.CreateWindowExW(0, self._CLASS, "malambito", 0, 0, 0, 0, 0, HWND_MESSAGE, None, hinst, None)
        dev = RAWINPUTDEVICE(1, 6, RIDEV_INPUTSINK, self._hwnd)  # teclado, aunque no estemos delante
        self._ok = bool(self._hwnd) and bool(u32.RegisterRawInputDevices(ctypes.byref(dev), 1, ctypes.sizeof(dev)))
        ready.set()
        if not self._ok:
            log.error("No se pudo activar Raw Input (error %s)", k32.GetLastError())
            if self._hwnd:
                u32.DestroyWindow(self._hwnd)
            return
        log.info("Teclado activo (Raw Input)")
        msg = wt.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))
        log.info("Teclado quitado")

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == WM_INPUT:
            size = wt.UINT(ctypes.sizeof(self._buf))
            n = u32.GetRawInputData(lparam, RID_INPUT, self._buf, ctypes.byref(size), ctypes.sizeof(RAWINPUTHEADER))
            if n not in (0, 0xFFFFFFFF):
                ri = RAWINPUT.from_buffer_copy(self._buf.raw[: ctypes.sizeof(RAWINPUT)])
                if ri.header.dwType == RIM_TYPEKEYBOARD:
                    kb = ri.keyboard
                    self._events.put((not (kb.Flags & RI_KEY_BREAK), kb.MakeCode, bool(kb.Flags & RI_KEY_E0), kb.VKey))
        elif msg == WM_CLOSE:
            dev = RAWINPUTDEVICE(1, 6, RIDEV_REMOVE, None)
            u32.RegisterRawInputDevices(ctypes.byref(dev), 1, ctypes.sizeof(dev))
            u32.DestroyWindow(hwnd)
            return 0
        elif msg == WM_DESTROY:
            u32.PostQuitMessage(0)
            return 0
        return u32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _dispatch(self) -> None:
        while True:
            is_down, scan, e0, raw_vk = self._events.get()
            if scan in (0, 0xFF) or raw_vk == 0xFF:
                continue  # teclas falsas que Windows mete (p. ej. Pausa)
            if e0 and scan in (0x2A, 0x36):
                continue  # Shift "fantasma" que acompaña a flechas/Inicio con Bloq Num
            vk = _SCAN_VK.get((scan, e0), raw_vk)
            try:
                self.handler(is_down, vk, _key_name(vk, scan, e0))
            except Exception:  # noqa: BLE001
                log.exception("Error manejando una tecla")
