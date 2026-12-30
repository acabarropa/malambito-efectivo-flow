"""Lo que no depende del sistema: audio, configuración, controles de limpieza. Sin red."""
import io
import json
import tempfile
import unittest
import wave
from array import array
from pathlib import Path
from unittest import mock

import httpx

from malambito import asr, audio, cleanup, config


class Audio(unittest.TestCase):
    def test_wav(self):
        pcm = array("h", [0, 1000, -1000, 32767]).tobytes()
        with wave.open(io.BytesIO(audio.to_wav_bytes(pcm))) as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, 16000))
            self.assertEqual(w.readframes(10), pcm)

    def test_recorder_level_and_data(self):
        r = audio.Recorder()
        block = array("h", [16384] * 512).tobytes()
        r._callback(block, 512, None, None)
        self.assertAlmostEqual(r.level, 0.5, places=3)
        r._callback(block, 512, None, None)
        self.assertEqual(r.stop(), block * 2)

    def test_too_short(self):
        self.assertEqual(asr.Transcriber(config.DEFAULTS).transcribe(b"\0" * 100), "")


class Config(unittest.TestCase):
    def test_migrates_old_config(self):
        with tempfile.TemporaryDirectory() as d:
            new, old = Path(d) / "data", Path(d) / "config.json"
            old.write_text(json.dumps({"tecla": "f9", "asr": {"motor": "groq"}}), encoding="utf-8")
            with mock.patch.multiple(config, DATA_DIR=new, CONFIG_PATH=new / "config.json", OLD_CONFIG_PATH=old):
                cfg = config.load()
                self.assertEqual((cfg["tecla"], cfg["asr"]["motor"]), ("f9", "groq"))
                self.assertIn("modelo_groq", cfg["asr"])
                self.assertTrue((new / "config.json").exists())


class Cleanup(unittest.TestCase):
    def test_gates(self):
        self.assertTrue(cleanup._passes_gates("eh quedamos a las cinco no a las seis", "Quedamos a las seis."))
        self.assertFalse(cleanup._passes_gates("qué hora es en Lima", "En Lima son las cinco de la tarde, " * 3))

    def test_claude_request(self):
        seen = {}

        def post(url, **kw):
            seen.update(kw, url=url)
            body = {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Hola."}]}
            return httpx.Response(200, json=body, request=httpx.Request("POST", url))

        with mock.patch.object(cleanup.httpx, "post", post), mock.patch.object(config, "get_key", lambda n: "k"):
            out = cleanup._claude("eh hola", config.DEFAULTS["proveedores"]["claude"], config.DEFAULTS)
        self.assertEqual(out, "Hola.")
        self.assertEqual(seen["headers"]["x-api-key"], "k")
        self.assertIn("eh hola", seen["json"]["messages"][0]["content"])


if __name__ == "__main__":
    unittest.main()
