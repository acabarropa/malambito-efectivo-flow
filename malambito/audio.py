"""Grabación del micrófono: PCM de 16 bits, 16 kHz, mono (lo que esperan Whisper y Gemini)."""
from __future__ import annotations

import io
import math
import threading
import wave
from array import array

import sounddevice as sd

SAMPLE_RATE = 16000


class Recorder:
    def __init__(self) -> None:
        self._chunks: list[bytes] = []
        self._stream: sd.RawInputStream | None = None
        self._lock = threading.Lock()
        self.level = 0.0  # nivel RMS reciente, para la animación de la pastilla

    def start(self) -> None:
        with self._lock:
            self._chunks = []
            self.level = 0.0
            self._stream = sd.RawInputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=512,
                callback=self._callback,
            )
            self._stream.start()

    def _callback(self, indata, frames, time_info, status) -> None:  # hilo de audio
        data = bytes(indata)
        self._chunks.append(data)
        samples = array("h", data)
        self.level = math.sqrt(sum(x * x for x in samples) / max(1, len(samples))) / 32768

    def stop(self) -> bytes:
        with self._lock:
            if self._stream is not None:
                try:
                    self._stream.stop()
                    self._stream.close()
                finally:
                    self._stream = None
            self.level = 0.0
            return b"".join(self._chunks)


def to_wav_bytes(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm)
    return buf.getvalue()
