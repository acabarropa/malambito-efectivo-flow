"""Lo que cambia entre Windows y Linux y no merece un módulo propio."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"
FROZEN = bool(getattr(sys, "frozen", False))  # instalado con el .exe, sin Python aparte

KEYSTORE = "el Administrador de credenciales de Windows" if WINDOWS else "el llavero del sistema"

_lock_file = None


def wayland() -> bool:
    return not WINDOWS and (os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY")))


def data_dir(name: str) -> Path:
    if WINDOWS:
        return Path(os.environ.get("APPDATA", str(Path.home()))) / name
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / name


def open_path(path) -> None:
    if not os.path.exists(path):
        return
    if WINDOWS:
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def first_instance(folder: Path) -> bool:
    """False si malambito ya está abierto."""
    global _lock_file
    if WINDOWS:
        import ctypes

        ctypes.windll.kernel32.CreateMutexW(None, False, "malambitoefectivoflow-unico")
        return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
    import fcntl

    _lock_file = open(folder / "malambito.lock", "w")  # noqa: SIM115 - abierto mientras viva la app
    try:
        fcntl.flock(_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def setup_process() -> None:
    if not WINDOWS:
        # El icono clásico no necesita GTK; en GNOME no hay bandeja y se usa el lanzador.
        os.environ.setdefault("PYSTRAY_BACKEND", "xorg")
        return
    import ctypes

    try:  # que la pastilla y el panel se vean nítidos en pantallas con escalado
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass
    try:  # icono propio en la barra de tareas (y no el de Python)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("malambitoefectivoflow")
    except Exception:  # noqa: BLE001
        pass
