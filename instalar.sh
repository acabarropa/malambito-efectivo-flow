#!/bin/sh
# Instala malambitoefectivoflow en Linux (Debian/Ubuntu, Fedora, Arch, openSUSE).
set -e
cd "$(dirname "$(readlink -f "$0")")"

if [ "$(id -u)" = 0 ]; then
    echo "Ejecútalo sin sudo: lo pide él mismo cuando hace falta." >&2
    exit 1
fi

echo "1/3 Paquetes del sistema (te pedirá la contraseña)…"
if command -v apt-get >/dev/null; then
    sudo apt-get update -q
    sudo apt-get install -y -q python3 python3-venv python3-tk libportaudio2 xclip wl-clipboard xdg-utils
elif command -v dnf >/dev/null; then
    sudo dnf install -y python3 python3-tkinter portaudio xclip wl-clipboard xdg-utils
elif command -v pacman >/dev/null; then
    sudo pacman -S --needed --noconfirm python tk portaudio xclip wl-clipboard xdg-utils
elif command -v zypper >/dev/null; then
    sudo zypper install -y python3 python3-tk portaudio xclip wl-clipboard xdg-utils
else
    echo "No conozco tu gestor de paquetes. Instala: Python 3.10+, Tk, PortAudio, xclip y wl-clipboard." >&2
fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "Hace falta Python 3.10 o más nuevo." >&2; exit 1; }

echo "2/3 Dependencias de Python…"
rm -rf .venv
python3 -m venv .venv
.venv/bin/python -m pip install -q --no-compile -r requirements.txt
.venv/bin/python -m pip uninstall -q -y pip  # ya no hace falta: 13 MB menos
chmod +x malambito.sh

echo "3/3 Lanzador en el menú de aplicaciones…"
.venv/bin/python -m malambito.shortcuts

if [ "$XDG_SESSION_TYPE" = wayland ] || [ -n "$WAYLAND_DISPLAY" ]; then
    cat <<'TXT'

Usas Wayland, que no deja que una app escuche una tecla global ni pegue en otra.
Para que funcione hay que añadir tu usuario al grupo «input» y darle acceso a
/dev/uinput. Ojo: con eso, cualquier programa que ejecutes con tu usuario podría
leer el teclado. Si no te convence, di que no y entra con una sesión X11 («Xorg»).
TXT
    printf "¿Dar ese permiso? [s/N] "
    read -r answer || answer=n
    case "$answer" in
        [sSyY]*)
            sudo usermod -aG input "$(id -un)"
            echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' |
                sudo tee /etc/udev/rules.d/60-malambito-uinput.rules >/dev/null
            echo uinput | sudo tee /etc/modules-load.d/malambito.conf >/dev/null
            sudo modprobe uinput || true
            sudo udevadm control --reload-rules && sudo udevadm trigger --name-match=uinput || true
            echo "Hecho. Cierra la sesión y vuelve a entrar para que surta efecto."
            ;;
    esac
fi
echo
echo "Listo. Ábrelo desde el menú de aplicaciones (malambito) o con ./malambito.sh"
