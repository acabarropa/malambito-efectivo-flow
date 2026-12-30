"""Abre la app entera (con otra carpeta de datos), prueba el panel y la cierra.

Uso: python tests/smoke.py [programa…]     (por defecto, este mismo Python)
"""
import os
import socket
import subprocess
import sys
import tempfile
import time

PORT = 47613


def send(cmd: bytes) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1) as s:
            s.sendall(cmd)
        return True
    except OSError:
        return False


def main() -> int:
    if send(b""):
        print("malambito ya está abierto; ciérralo antes")
        return 2
    cmd = sys.argv[1:] or [sys.executable, "-m", "malambito"]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        env = {**os.environ, "APPDATA": d, "XDG_DATA_HOME": d}
        p = subprocess.Popen(cmd, env=env)
        end = time.time() + 20
        while time.time() < end and not send(b"show"):
            time.sleep(0.2)
        time.sleep(1)
        second = subprocess.run(cmd, env=env, timeout=20).returncode  # segunda copia: avisa y sale
        for c in (b"keys", b"off", b"on"):
            send(c)
            time.sleep(1)
        shot = os.environ.get("SMOKE_SHOT")
        if shot:
            from PIL import ImageGrab

            ImageGrab.grab().save(shot)
        send(b"quit")
        code = p.wait(10)
        with open(os.path.join(d, "malambitoefectivoflow", "malambito.log"), encoding="utf-8") as f:
            log = f.read()
    print(log)
    ok = (code, second) == (0, 0) and "Cerrando" in log and "Traceback" not in log and "Teclado activo" in log
    print("OK" if ok else f"FALLO (código {code}, segunda copia {second})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
