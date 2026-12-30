import logging
import socket
import sys

from malambito import config as cfgmod
from malambito import plataforma


def main() -> None:
    cfgmod.DATA_DIR.mkdir(parents=True, exist_ok=True)
    handlers = [logging.FileHandler(cfgmod.LOG_PATH, encoding="utf-8")]
    if sys.stdout is not None:  # con pythonw no hay consola
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )
    for noisy in ("httpx", "httpcore", "httpx2"):  # no llenar el log con cada petición
        logging.getLogger(noisy).setLevel(logging.WARNING)
    hidden = "--oculto" in sys.argv  # el arranque automático no abre el panel

    plataforma.setup_process()
    from malambito.app import CONTROL_PORT

    # Una sola instancia: si ya está abierta, pedirle que muestre el panel y salir.
    if not plataforma.first_instance(cfgmod.DATA_DIR):
        if not hidden:
            try:
                with socket.create_connection(("127.0.0.1", CONTROL_PORT), timeout=2) as s:
                    s.sendall(b"show")
            except OSError:
                logging.warning("Ya hay una instancia, pero no responde.")
        return

    from malambito.icons import ensure_ico

    ensure_ico()

    from malambito.app import App

    App(show_panel=not hidden).run()


if __name__ == "__main__":
    main()
