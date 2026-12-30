"""Google Gemini: transcribe y limpia. Es el motor principal.

Transcribe el audio directamente (Gemini entiende audio) y también sirve para la limpieza.
La clave es gratis en https://aistudio.google.com/apikey con tu cuenta de Google.
"""
from __future__ import annotations

import base64
import logging
import re
import queue
import threading
import time

import httpx

from . import config as cfgmod
from .audio import to_wav_bytes

log = logging.getLogger(__name__)

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
KEYS_URL = "https://aistudio.google.com/apikey"

_lock = threading.Lock()
_cache: dict = {"key": None, "t": 0.0, "ids": []}

# Probados en dic. 2026 con el plan gratis: 3.5-flash-lite responde siempre en ~1,5 s;
# 3.5-flash se cuelga o da 429 a menudo.
# Los más nuevos (3.6+) a veces se quedan colgados más de 60 s en el plan gratis.
PREFERRED = ["gemini-flash-lite-latest", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]

_SKIP = ("tts", "image", "live", "audio", "embedding", "aqa", "veo", "imagen", "robotics", "computer", "nano", "banana")


def key() -> str | None:
    return cfgmod.get_key("gemini")


def _headers(k: str | None = None) -> dict:
    k = k or key()
    if not k:
        raise RuntimeError("Falta la clave de Gemini")
    return {"x-goog-api-key": k}


def _check(r: httpx.Response) -> None:
    if r.status_code in (400, 401, 403) and "API key" in r.text:
        raise RuntimeError("Gemini rechazó la clave")
    if r.status_code == 403:
        raise RuntimeError("Gemini: acceso denegado (¿la API está activada en tu cuenta?)")
    if r.status_code == 429:
        raise RuntimeError("Gemini: límite gratuito alcanzado, espera un poco")
    r.raise_for_status()


def _version(name: str) -> float:
    m = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
    return float(m.group(1)) if m else 0.0


def list_models(k: str | None = None, force: bool = False) -> list[str]:
    """Modelos de texto 'flash' que admiten generateContent, del más nuevo al más viejo."""
    k = k or key()
    with _lock:
        if not force and _cache["key"] == k and time.time() - _cache["t"] < 3600 and _cache["ids"]:
            return _cache["ids"]
    r = httpx.get(BASE_URL + "/models", headers=_headers(k), params={"pageSize": 200}, timeout=10)
    _check(r)
    ids = []
    for m in r.json().get("models", []):
        name = m.get("name", "").removeprefix("models/")
        if "generateContent" not in m.get("supportedGenerationMethods", []):
            continue
        if "flash" not in name or any(s in name for s in _SKIP):
            continue
        ids.append(name)
    # Más nuevo primero; dentro de la misma versión, 'flash' antes que 'flash-lite', estable antes que preview.
    ids.sort(key=lambda n: (-_version(n), "lite" in n, "preview" in n or "exp" in n, len(n)))
    with _lock:
        _cache.update(key=k, t=time.time(), ids=ids)
    return ids


def candidates(configured: str | None = None) -> list[str]:
    """Modelos a probar en orden: el configurado, los preferidos, y luego el resto."""
    ids = list_models()
    if not ids:
        raise RuntimeError("Gemini no ofrece ningún modelo flash")
    order = list(dict.fromkeys(m for m in [configured, *PREFERRED] if m and m in ids))
    order += [m for m in ids if m not in order]
    return order


def pick(configured: str | None = None) -> str:
    return candidates(configured)[0]


def forget_models() -> None:
    with _lock:
        _cache.update(key=None, t=0.0, ids=[])


_THINKING = [{"thinkingLevel": "minimal"}, {"thinkingLevel": "low"}, None]
_thinking_ok: dict = {}  # modelo -> índice en _THINKING que funcionó


def _post(model: str, body: dict, timeout: float) -> httpx.Response:
    start = _thinking_ok.get(model, 0)
    for i in range(start, len(_THINKING)):
        b = dict(body, generationConfig=dict(body["generationConfig"]))
        if _THINKING[i]:
            b["generationConfig"]["thinkingConfig"] = _THINKING[i]
        r = httpx.post(
            f"{BASE_URL}/models/{model}:generateContent", headers=_headers(), json=b,
            timeout=httpx.Timeout(timeout, connect=6),
        )
        if r.status_code == 400 and "API key" not in r.text and i < len(_THINKING) - 1:
            continue  # este modelo no acepta ese nivel de razonamiento: probar el siguiente
        _thinking_ok[model] = i
        return r
    return r


def _text(data: dict) -> str:
    cands = data.get("candidates") or []
    if not cands:
        raise RuntimeError(f"Gemini no devolvió texto ({data.get('promptFeedback', {}).get('blockReason', 'sin motivo')})")
    return "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []) if not p.get("thought"))


def generate(parts: list, system: str | None = None, model: str | None = None, timeout: float = 12,
             hedge: float = 2.5) -> str:
    """Pide a Gemini y devuelve la primera respuesta buena.

    El plan gratis a veces tarda mucho en contestar. Si un modelo no responde en `hedge`
    segundos (o falla), se lanza la misma petición a otro modelo en paralelo y gana el primero.
    """
    body: dict = {"contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": 0}}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    models = candidates(model)[:3]
    results: queue.Queue = queue.Queue()

    def worker(m: str) -> None:
        try:
            r = _post(m, body, timeout)
            if r.status_code in (429, 500, 503):
                results.put(("err", m, f"{r.status_code}"))
                return
            _check(r)
            results.put(("ok", m, _text(r.json())))
        except Exception as e:  # noqa: BLE001
            results.put(("err", m, type(e).__name__ if isinstance(e, httpx.TransportError) else str(e)))

    pending = list(models)
    running = 0
    errors = []
    deadline = time.time() + timeout + hedge * len(models)

    def launch() -> None:
        nonlocal running
        m = pending.pop(0)
        threading.Thread(target=worker, args=(m,), daemon=True, name=f"gemini-{m}").start()
        running += 1

    launch()
    while running:
        wait = hedge if pending else max(0.1, deadline - time.time())
        try:
            kind, m, val = results.get(timeout=wait)
        except queue.Empty:
            if pending:
                log.info("Gemini tarda; lanzo también %s", pending[0])
                launch()
                continue
            break
        running -= 1
        if kind == "ok":
            return val
        errors.append(f"{m}: {val}")
        if "clave" in val:
            raise RuntimeError(val)
        if pending:
            launch()
    raise RuntimeError("Gemini no respondió (" + "; ".join(errors or ["tiempo agotado"]) + ")")


ASR_PROMPT = (
    "Transcribe este audio palabra por palabra, en el MISMO idioma en que se habla "
    "(si habla en inglés, en inglés; si mezcla español e inglés, respeta la mezcla). "
    "Nunca traduzcas, no resumas, no respondas a lo que se dice. "
    "Ejemplo: si dice 'el render falló, can you check it please', escribe exactamente eso, "
    "nunca 'puedes revisarlo, por favor'. "
    "Incluye las muletillas tal cual. Si no se oye nada de voz, devuelve una cadena vacía. "
    "Devuelve solo la transcripción, sin comillas ni comentarios."
)


def transcribe(audio: bytes, vocab: list[str] | None = None, model: str | None = None) -> str:
    prompt = ASR_PROMPT
    if vocab:
        prompt += " Nombres que pueden aparecer (escríbelos así): " + ", ".join(vocab) + "."
    wav = base64.b64encode(to_wav_bytes(audio)).decode("ascii")
    text = generate([{"inline_data": {"mime_type": "audio/wav", "data": wav}}, {"text": prompt}], model=model)
    text = text.strip().strip('"').strip()
    # Con audio casi vacío, Gemini a veces "transcribe" la lista de vocabulario: eso no es voz.
    if vocab and text:
        words = {w.strip(" .,").lower() for w in re.split(r"[,.\n]", text) if w.strip(" .,")}
        if words and words <= {v.lower() for v in vocab}:
            log.info("Gemini devolvió solo palabras del vocabulario (%r): lo trato como silencio", text)
            return ""
    return text

