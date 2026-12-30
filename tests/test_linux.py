"""Linux de verdad: tecla global, pegado y ventanas, con X11 (Xvfb) y con uinput/evdev."""
import os
import sys
import time
import unittest
from unittest import mock

LINUX = sys.platform.startswith("linux")
if LINUX:
    from malambito import hotkeys_linux as hk
    from malambito import paste_linux


def wait(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end and not cond():
        time.sleep(0.02)
    return cond()


@unittest.skipUnless(LINUX and os.environ.get("DISPLAY"), "necesita X11")
class X11(unittest.TestCase):
    def test_right_ctrl_and_restart(self):
        from Xlib import X, display
        from Xlib.ext import xtest

        seen = []
        keys = hk.X11Keys(lambda d, vk, n: seen.append((d, vk)))
        d = display.Display()
        for _ in range(2):  # apagar y volver a encender
            seen.clear()
            keys.start()
            for code in (105, 38):  # Ctrl derecho, A
                xtest.fake_input(d, X.KeyPress, code)
                d.sync()
                time.sleep(0.1)
                xtest.fake_input(d, X.KeyRelease, code)
                d.sync()
            self.assertTrue(wait(lambda: len(seen) == 4), seen)
            self.assertEqual(seen[:2], [(True, 0xA3), (False, 0xA3)])
            self.assertEqual([s[0] for s in seen[2:]], [True, False])
            keys.stop()
            self.assertFalse(keys.active)

    def test_paste_into_window(self):
        import tkinter as tk

        import pyperclip

        from malambito.paste import paste_text

        root = tk.Tk()
        entry = tk.Entry(root)
        entry.pack()
        root.update()
        entry.focus_force()
        root.update()
        pyperclip.copy("antes")
        import threading

        t = threading.Thread(target=paste_text, args=("mondá, ¿qué tal?", {"espacio_final": False}))
        t.start()
        end = time.time() + 5
        while time.time() < end and (t.is_alive() or not entry.get()):
            root.update()
            time.sleep(0.01)
        t.join()
        self.assertEqual(entry.get(), "mondá, ¿qué tal?")
        self.assertEqual(pyperclip.paste(), "antes")
        root.destroy()


@unittest.skipUnless(LINUX and os.access("/dev/uinput", os.W_OK), "necesita /dev/uinput")
class Evdev(unittest.TestCase):
    def test_read_right_ctrl(self):
        # Teclado virtual con otro nombre, como si fuera uno físico.
        with mock.patch.object(hk, "VIRTUAL_NAME", "teclado-de-prueba"):
            fd = paste_linux._virtual_keyboard()
        time.sleep(0.5)
        seen = []
        keys = hk.EvdevKeys(lambda d, vk, n: seen.append((d, vk)))
        for _ in range(2):
            seen.clear()
            keys.start()
            paste_linux._uinput_key(fd, 97, True)
            self.assertTrue(wait(lambda: 97 in hk.held))
            paste_linux._uinput_key(fd, 97, False)
            self.assertTrue(wait(lambda: len(seen) == 2), seen)
            self.assertEqual(seen, [(True, 0xA3), (False, 0xA3)])
            keys.stop()
            self.assertFalse(keys.active)

    def test_ignores_own_keyboard(self):
        fd = None
        with mock.patch.object(paste_linux, "_uinput", None):
            fd = paste_linux._virtual_keyboard()
        time.sleep(0.5)
        reader = hk.EvdevKeys(lambda *a: None)
        reader._fds, reader._seen = {}, set()
        reader._scan()
        import fcntl

        names = []
        for f in reader._fds:
            buf = bytearray(256)
            fcntl.ioctl(f, hk._ioc_read(0x06, 256), buf)
            names.append(buf.split(b"\0")[0].decode())
            os.close(f)
        os.close(fd)
        self.assertNotIn(hk.VIRTUAL_NAME, names)


class Repeat(unittest.TestCase):
    @unittest.skipUnless(LINUX, "solo Linux")
    def test_x11_autorepeat_is_not_a_release(self):
        seen = []
        r = hk._Reader(lambda d, vk, n: seen.append(d))
        for ev in ((True, 67, 0), (False, 67, 500), (True, 67, 500), (False, 67, 530), (True, 67, 530), (False, 67, 600)):
            r._events.put(ev)
        wait(lambda: False, 0.3)
        self.assertEqual((seen[0], seen[-1], seen.count(False)), (True, False, 1))


if __name__ == "__main__":
    unittest.main()
