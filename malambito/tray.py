"""Icono en la bandeja del sistema. Clic izquierdo abre el panel."""
from __future__ import annotations

import logging

import pystray

from . import config as cfgmod
from .icons import make_icon
from .plataforma import open_path

log = logging.getLogger(__name__)


class Tray:
    def __init__(self, app) -> None:
        self.app = app
        engines = ["ninguno", *app.cfg["proveedores"].keys()]

        def choose(name):
            def action(icon, item):
                app.set_cleanup_engine(name)

            return action

        def is_current(name):
            def checked(item):
                return app.cfg["limpieza"]["motor"] == name

            return checked

        def open_panel(icon, item):
            app.open_panel()

        def open_keys(icon, item):
            app.open_keys()

        def toggle(icon, item):
            app.set_enabled(not app.enabled)

        def open_history(icon, item):
            open_path(cfgmod.HISTORY_PATH)

        def open_log(icon, item):
            open_path(cfgmod.LOG_PATH)

        def reload_cfg(icon, item):
            app.reload_config()

        def quit_app(icon, item):
            app.quit()

        menu = pystray.Menu(
            pystray.MenuItem("Abrir panel", open_panel, default=True),
            pystray.MenuItem("Encendido", toggle, checked=lambda item: app.enabled),
            pystray.MenuItem("API keys…", open_keys),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda item: app.asr_status()[1], None, enabled=False),
            pystray.MenuItem(
                "Limpieza",
                pystray.Menu(
                    *[pystray.MenuItem(n, choose(n), checked=is_current(n), radio=True) for n in engines]
                ),
            ),
            pystray.MenuItem("Recargar configuración", reload_cfg),
            pystray.MenuItem("Ver historial", open_history),
            pystray.MenuItem("Ver log", open_log),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Cerrar malambito", quit_app),
        )
        self.icon = pystray.Icon(cfgmod.APP_NAME, make_icon(64), "malambitoefectivoflow", menu)

    def set_paused(self, paused: bool) -> None:
        try:
            self.icon.icon = make_icon(64, paused=paused)
            self.icon.title = "malambitoefectivoflow - apagado" if paused else "malambitoefectivoflow"
        except Exception:  # noqa: BLE001 - escritorio sin bandeja
            log.debug("No pude cambiar el icono", exc_info=True)

    def start(self) -> None:
        try:
            self.icon.run_detached()
        except Exception as e:  # noqa: BLE001 - p. ej. GNOME, que no tiene bandeja
            log.warning("Sin icono en la bandeja (%s); usa el lanzador para abrir el panel", e)

    def stop(self) -> None:
        try:
            self.icon.stop()
        except Exception:  # noqa: BLE001
            pass
