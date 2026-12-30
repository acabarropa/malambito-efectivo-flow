"""Guarda o borra claves de API en el almacén seguro del sistema.

Uso:
    python -m malambito.claves groq          (te pide la clave sin mostrarla)
    python -m malambito.claves anthropic
    python -m malambito.claves gemini --borrar
"""
import getpass
import sys

from . import config as cfgmod
from .plataforma import KEYSTORE

VALID = sorted(cfgmod.ENV_KEYS)


def main() -> None:
    args = sys.argv[1:]
    if not args or args[0] not in VALID:
        print(f"Uso: python -m malambito.claves <{'|'.join(VALID)}> [--borrar]")
        sys.exit(1)
    name = args[0]
    if "--borrar" in args:
        cfgmod.delete_key(name)
        print(f"Clave '{name}' borrada.")
        return
    value = getpass.getpass(f"Pega la clave de {name} (no se verá) y pulsa Enter: ").strip()
    if not value:
        print("No se guardó nada.")
        return
    cfgmod.set_key(name, value)
    print(f"Clave '{name}' guardada en {KEYSTORE}.")


if __name__ == "__main__":
    main()
