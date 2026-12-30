"""Configuración y claves de malambitoefectivoflow.

- config.json, historial y log van a la carpeta de datos del usuario:
  %APPDATA%\\malambitoefectivoflow o ~/.local/share/malambitoefectivoflow.
- Las claves de API se guardan en el almacén seguro del sistema (keyring: Administrador
  de credenciales, GNOME Keyring o KWallet), nunca en archivos. También se aceptan variables de entorno.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
from pathlib import Path

from .plataforma import data_dir

APP_NAME = "malambitoefectivoflow"
APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = data_dir(APP_NAME)
CONFIG_PATH = DATA_DIR / "config.json"
OLD_CONFIG_PATH = APP_DIR / "config.json"  # donde vivía antes
HISTORY_PATH = DATA_DIR / "historial.jsonl"
LOG_PATH = DATA_DIR / "malambito.log"

# Variables de entorno que se aceptan como alternativa al keyring.
ENV_KEYS = {
    "groq": "GROQ_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}

DEFAULTS: dict = {
    # "es", "en", ... o "auto" para que Whisper detecte el idioma.
    "idioma": "auto",
    # Mantener pulsada para grabar, soltar para pegar. Doble toque = manos libres.
    # Opciones: "alt gr", "right ctrl", "right shift", "caps lock", "f9".
    "tecla": "right ctrl",
    # Toques más cortos que esto se ignoran (así Alt Gr+2 = @ no dispara nada).
    "duracion_minima": 0.35,
    "asr": {
        # "gemini" (principal) o "groq". El otro se usa de respaldo si el principal falla.
        "motor": "gemini",
        "modelo_groq": "whisper-large-v3",
    },
    "limpieza": {
        # "ninguno" o el nombre de uno de los proveedores de abajo (Gemini usa Groq de respaldo).
        "motor": "gemini",
    },
    "proveedores": {
        "groq": {
            "tipo": "openai",
            "base_url": "https://api.groq.com/openai/v1",
            "modelo": "openai/gpt-oss-120b",
            "clave": "groq",
            "extra": {},
        },
        "gemini": {
            "tipo": "openai",
            "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
            "modelo": "gemini-2.5-flash",
            "clave": "gemini",
            "extra": {},
        },
        "openrouter": {
            "tipo": "openai",
            "base_url": "https://openrouter.ai/api/v1",
            "modelo": "meta-llama/llama-3.3-70b-instruct:free",
            "clave": "openrouter",
            "extra": {},
        },
        "claude": {
            "tipo": "anthropic",
            # claude-haiku-5-5 es más rápido y mucho más barato; cámbialo aquí si quieres.
            "modelo": "claude-opus-5-5",
            "esfuerzo": "low",
            "clave": "anthropic",
        },
    },
    # Nombres y palabras que Whisper y la limpieza deben escribir bien.
    "diccionario": ["malambito"],
    # "portapapeles" (Ctrl+V, recomendado), "terminal" (Ctrl+Mayús+V) o "escribir"
    # (tecla a tecla, para apps que bloquean pegar; solo Windows).
    "pegado": "portapapeles",
    "espacio_final": True,
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load() -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists() and OLD_CONFIG_PATH.exists():
        shutil.copy(OLD_CONFIG_PATH, CONFIG_PATH)
    if not CONFIG_PATH.exists():
        save(DEFAULTS)
        return copy.deepcopy(DEFAULTS)
    # utf-8-sig: tolera el BOM que añaden el Bloc de notas o PowerShell.
    with open(CONFIG_PATH, encoding="utf-8-sig") as f:
        user = json.load(f)
    return _merge(DEFAULTS, user)


def save(cfg: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def get_key(name: str | None) -> str | None:
    if not name:
        return None
    try:
        import keyring

        val = keyring.get_password(APP_NAME, name)
        if val:
            return val
    except Exception:
        pass
    env = ENV_KEYS.get(name)
    return os.environ.get(env) if env else None


def set_key(name: str, value: str) -> None:
    import keyring

    keyring.set_password(APP_NAME, name, value)


def delete_key(name: str) -> None:
    import keyring

    keyring.delete_password(APP_NAME, name)
