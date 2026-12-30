"""Accesos directos: escritorio, menú de aplicaciones y arranque automático.

Uso:  python -m malambito.shortcuts      → crea los del escritorio y el menú.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from . import config as cfgmod
from .icons import ensure_ico, make_icon
from .plataforma import FROZEN, WINDOWS

NAME = "malambitoefectivoflow"
CREATE_NO_WINDOW = 0x08000000


def _command() -> tuple[str, str]:
    """(programa, argumentos) para abrir malambito."""
    if FROZEN:
        return sys.executable, ""
    if WINDOWS:
        return str(cfgmod.APP_DIR / ".venv" / "Scripts" / "pythonw.exe"), "-m malambito"
    return str(cfgmod.APP_DIR / "malambito.sh"), ""


def _startup_path() -> Path:
    if WINDOWS:
        base = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        return base / f"{NAME}.lnk"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / f"{NAME}.desktop"


def _create_lnk(special_folder: str, hidden: bool = False) -> str:
    """special_folder: 'Desktop', 'Programs' o 'Startup' (nombres de [Environment]::GetFolderPath)."""
    program, args = _command()
    icon = program if FROZEN else ensure_ico()
    args = (args + (" --oculto" if hidden else "")).strip()

    def q(value) -> str:  # comillas simples de PowerShell
        return "'" + str(value).replace("'", "''") + "'"

    ps = (
        f"$f=[Environment]::GetFolderPath('{special_folder}');"
        f"$p=Join-Path $f '{NAME}.lnk';"
        "$l=(New-Object -ComObject WScript.Shell).CreateShortcut($p);"
        f"$l.TargetPath={q(program)};"
        f"$l.Arguments={q(args)};"
        f"$l.WorkingDirectory={q(Path(program).parent if FROZEN else cfgmod.APP_DIR)};"
        f"$l.IconLocation={q(f'{icon},0')};"
        "$l.Description='Dictado por voz';"
        "$l.Save(); Write-Output $p"
    )
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True, text=True, creationflags=CREATE_NO_WINDOW, check=True,
    )
    return out.stdout.strip()


def _create_desktop_entry(path: Path, hidden: bool = False) -> str:
    icon = cfgmod.DATA_DIR / "malambito.png"
    if not icon.exists():
        icon.parent.mkdir(parents=True, exist_ok=True)
        make_icon(256).save(icon)
    program, _ = _command()
    quoted = program.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "[Desktop Entry]\nType=Application\nName=malambito\nComment=Dictado por voz\n"
        f'Exec="{quoted}"{" --oculto" if hidden else ""}\nIcon={icon}\nTerminal=false\n'
        "Categories=Utility;AudioVideo;\n",
        encoding="utf-8",
    )
    return str(path)


def startup_enabled() -> bool:
    return _startup_path().exists()


def set_startup(on: bool) -> None:
    if not on:
        _startup_path().unlink(missing_ok=True)
    elif WINDOWS:
        _create_lnk("Startup", hidden=True)
    else:
        _create_desktop_entry(_startup_path(), hidden=True)


def create_all() -> list[str]:
    if WINDOWS:
        return [_create_lnk("Desktop"), _create_lnk("Programs")]
    apps = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications"
    return [_create_desktop_entry(apps / f"{NAME}.desktop")]


if __name__ == "__main__":
    print("\n".join(create_all()))
