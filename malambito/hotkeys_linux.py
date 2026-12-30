"""Teclado en Linux.

- X11: extensión RECORD (no necesita permisos).
- Wayland: no deja escuchar teclas a otras apps, así que se lee /dev/input
  directamente. Hace falta estar en el grupo «input» (instalar.sh lo ofrece).

Los códigos de X11 son los del kernel + 8, así que los dos comparten tabla.
"""
from __future__ import annotations

import fcntl
import glob
import logging
import os
import queue
import select
import struct
import threading

from .hotkeys import VK_NAMES

log = logging.getLogger(__name__)

# Código del kernel (linux/input-event-codes.h) → código virtual que usa la app.
CODE_VK = {
    29: 0xA2, 97: 0xA3, 56: 0xA4, 100: 0xA5, 42: 0xA0, 54: 0xA1, 125: 0x5B, 126: 0x5C, 58: 0x14,
    57: 0x20, 28: 0x0D, 14: 0x08, 15: 0x09, 1: 0x1B, 87: 0x7A, 88: 0x7B,
    **{59 + i: 0x70 + i for i in range(10)},  # F1-F10
}
MODIFIER_CODES = {29, 97, 56, 100, 42, 54, 125, 126}
VIRTUAL_NAME = "malambito-teclado"  # nuestro teclado virtual (paste_linux): no escucharse a uno mismo

held: set[int] = set()  # modificadores pulsados ahora (solo evdev)


def translate(code: int) -> tuple[int, str]:
    vk = CODE_VK.get(code)
    if vk is None:
        return 0x1000 + code, f"tecla {code}"
    if 0x70 <= vk <= 0x87:
        return vk, f"f{vk - 0x6F}"
    return vk, VK_NAMES[vk]


class _Reader:
    """Cola + hilo que avisa a la app, para no frenar la lectura."""

    def __init__(self, handler) -> None:
        self.handler = handler
        self._events: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        threading.Thread(target=self._dispatch, daemon=True, name="teclas").start()

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _dispatch(self) -> None:
        pending = None
        while True:
            is_down, code, when = pending or self._events.get()
            pending = None
            if not is_down:
                # Al mantener una tecla, X11 repite «soltar + pulsar» con la misma hora: no es soltarla.
                try:
                    nxt = self._events.get(timeout=0.015)
                    if nxt[0] and nxt[1] == code and when is not None and nxt[2] - when <= 1:
                        continue
                    pending = nxt
                except queue.Empty:
                    pass
            vk, name = translate(code)
            try:
                self.handler(is_down, vk, name)
            except Exception:  # noqa: BLE001
                log.exception("Error manejando una tecla")


class X11Keys(_Reader):
    def start(self) -> None:
        if self.active:
            return
        from Xlib import X, display
        from Xlib.ext import record
        from Xlib.protocol import rq

        self._ctl, self._data = display.Display(), display.Display()
        if not self._ctl.has_extension("RECORD"):
            raise OSError("X11 sin la extensión RECORD")
        self._ctx = self._ctl.record_create_context(
            0, [record.AllClients],
            [{
                "core_requests": (0, 0), "core_replies": (0, 0), "ext_requests": (0, 0, 0, 0),
                "ext_replies": (0, 0, 0, 0), "delivered_events": (0, 0),
                "device_events": (X.KeyPress, X.KeyRelease), "errors": (0, 0),
                "client_started": False, "client_died": False,
            }],
        )
        self._ctl.sync()
        parser = rq.EventField(None)
        ready = threading.Event()

        def callback(reply) -> None:
            if reply.category == record.StartOfData:
                ready.set()
            if reply.category != record.FromServer or reply.client_swapped:
                return
            data = reply.data
            while len(data):
                ev, data = parser.parse_binary_value(data, self._data.display, None, None)
                if ev.type in (X.KeyPress, X.KeyRelease):
                    self._events.put((ev.type == X.KeyPress, ev.detail - 8, ev.time))

        def loop() -> None:
            self._data.record_enable_context(self._ctx, callback)
            log.info("Teclado quitado")

        self._thread = threading.Thread(target=loop, daemon=True, name="x11-record")
        self._thread.start()
        if not ready.wait(3):
            raise OSError("X11 no deja escuchar el teclado")
        log.info("Teclado activo (X11)")

    def stop(self) -> None:
        if self.active:
            self._ctl.record_disable_context(self._ctx)
            self._ctl.sync()
            self._thread.join(2)
            self._ctl.record_free_context(self._ctx)
            self._ctl.close()
            self._data.close()
        self._thread = None


EV_KEY = 1
_EVENT = struct.Struct("llHHi")  # struct input_event


def _ioc_read(nr: int, size: int) -> int:
    return (2 << 30) | (size << 16) | (ord("E") << 8) | nr


def _is_keyboard(fd: int) -> bool:
    name = bytearray(256)
    keys = bytearray(96)
    try:
        fcntl.ioctl(fd, _ioc_read(0x06, len(name)), name)  # EVIOCGNAME
        fcntl.ioctl(fd, _ioc_read(0x20 + EV_KEY, len(keys)), keys)  # EVIOCGBIT
    except OSError:
        return False
    if name.split(b"\0")[0].decode(errors="replace") == VIRTUAL_NAME:
        return False
    return all(keys[c // 8] >> (c % 8) & 1 for c in (30, 57))  # tiene A y espacio


class EvdevKeys(_Reader):
    RESCAN = 5.0  # segundos: detectar teclados que se conectan después

    def _scan(self) -> None:
        for path in glob.glob("/dev/input/event*"):
            if path in self._seen:
                continue
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                continue
            self._seen.add(path)
            if _is_keyboard(fd):
                self._fds[fd] = path
            else:
                os.close(fd)
        self._seen &= set(glob.glob("/dev/input/event*"))

    def start(self) -> None:
        if self.active:
            return
        self._fds: dict[int, str] = {}
        self._seen: set[str] = set()
        self._scan()
        if not self._fds:
            raise OSError("sin permiso para leer el teclado: ejecuta ./instalar.sh y reinicia la sesión")
        self._wake_r, self._wake_w = os.pipe()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="evdev")
        self._thread.start()
        log.info("Teclado activo (evdev, %d teclados)", len(self._fds))

    def stop(self) -> None:
        if self.active:
            os.write(self._wake_w, b"x")
            self._thread.join(2)
            os.close(self._wake_w)
        self._thread = None

    def _loop(self) -> None:
        while True:
            ready, _, _ = select.select([self._wake_r, *self._fds], [], [], self.RESCAN)
            if self._wake_r in ready:
                break
            if not ready:
                self._scan()
            for fd in ready:
                try:
                    data = os.read(fd, _EVENT.size * 64)
                except BlockingIOError:
                    continue
                except OSError:  # desconectado
                    self._seen.discard(self._fds.pop(fd))
                    os.close(fd)
                    continue
                for _s, _us, kind, code, value in _EVENT.iter_unpack(data):
                    if kind != EV_KEY or value == 2 or code >= 0x100:  # 2 = repetición; 0x100+ = ratón
                        continue
                    if code in MODIFIER_CODES:
                        (held.add if value else held.discard)(code)
                    self._events.put((bool(value), code, None))
        for fd in [*self._fds, self._wake_r]:
            os.close(fd)
        held.clear()
        log.info("Teclado quitado")
