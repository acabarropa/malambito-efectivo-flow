"""Groq: comprobar la clave y elegir el mejor modelo que haya disponible.

Groq retira modelos de vez en cuando. En vez de depender de un nombre fijo,
preguntamos qué modelos hay (una vez por hora) y usamos el primero de la lista
de preferencia que exista.
"""
from __future__ import annotations

import logging
import threading
import time

import httpx

from . import config as cfgmod

log = logging.getLogger(__name__)

BASE_URL = "https://api.groq.com/openai/v1"
KEYS_URL = "https://console.groq.com/keys"

# De más a menos preferido.
ASR_MODELS = ["whisper-large-v3", "whisper-large-v3-turbo"]
TEXT_MODELS = [
    "openai/gpt-oss-120b",  # gratis en 2026 (Llama salió del plan gratis en agosto 2026)
    "openai/gpt-oss-20b",
    "moonshotai/kimi-k2-instruct",
    "llama-3.3-70b-versatile",
    "qwen/qwen3-32b",
]

_lock = threading.Lock()
_cache: dict = {"key": None, "t": 0.0, "ids": []}


def key() -> str | None:
    return cfgmod.get_key("groq")


def headers(k: str | None = None) -> dict:
    k = k or key()
    if not k:
        raise RuntimeError("Falta la clave de Groq: pégala en el panel")
    return {"Authorization": f"Bearer {k}"}


def list_models(k: str | None = None, force: bool = False) -> list[str]:
    """IDs de modelos disponibles. Lanza error si la clave no vale."""
    k = k or key()
    with _lock:
        if not force and _cache["key"] == k and time.time() - _cache["t"] < 3600 and _cache["ids"]:
            return _cache["ids"]
    r = httpx.get(BASE_URL + "/models", headers=headers(k), timeout=10)
    if r.status_code == 401:
        raise RuntimeError("Groq rechazó la clave")
    if r.status_code == 403:
        raise RuntimeError("Groq bloquea tu conexión (¿VPN?)")
    r.raise_for_status()
    ids = sorted(m["id"] for m in r.json().get("data", []) if m.get("active", True))
    with _lock:
        _cache.update(key=k, t=time.time(), ids=ids)
    return ids


def pick(preferred: list[str], configured: str | None = None) -> str:
    """El modelo configurado si existe; si no, el primero disponible de la lista."""
    try:
        ids = set(list_models())
    except Exception as e:  # noqa: BLE001
        log.warning("No pude listar los modelos de Groq: %s", e)
        return configured or preferred[0]
    for m in ([configured] if configured else []) + preferred:
        if m in ids:
            return m
    return configured or preferred[0]


def forget_models() -> None:
    with _lock:
        _cache.update(key=None, t=0.0, ids=[])


# Cuando Groq falla por red/VPN, lo saltamos un rato y vamos directo al respaldo (Gemini).
_down_until = 0.0


def mark_down(seconds: float = 120) -> None:
    global _down_until
    _down_until = time.time() + seconds


def mark_up() -> None:
    global _down_until
    _down_until = 0.0


def is_down() -> bool:
    return time.time() < _down_until
