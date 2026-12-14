"""Unit tests for experimental Qwen3-TTS backend (no MLX required)."""

from __future__ import annotations

import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from context.tts_local import LocalTTSBackend
from context.tts_qwen3 import (
    Qwen3TtsBackend,
    make_tts_backend,
    qwen3_config,
    qwen3_enabled,
    reset_qwen3_for_tests,
)


class Qwen3ConfigTests(unittest.TestCase):
    def tearDown(self) -> None:
        os.environ.pop("VEGA_TTS_QWEN3", None)
        reset_qwen3_for_tests()

    def test_disabled_by_default(self) -> None:
        self.assertFalse(qwen3_enabled({}))
        self.assertFalse(qwen3_enabled({"tts_qwen3": {"enabled": False}}))

    def test_toml_enable(self) -> None:
        self.assertTrue(qwen3_enabled({"tts_qwen3": {"enabled": True}}))

    def test_env_override(self) -> None:
        os.environ["VEGA_TTS_QWEN3"] = "0"
        self.assertFalse(qwen3_enabled({"tts_qwen3": {"enabled": True}}))
        os.environ["VEGA_TTS_QWEN3"] = "1"
        self.assertTrue(qwen3_enabled({"tts_qwen3": {"enabled": False}}))

    def test_factory_priority_qwen3_over_rvc(self) -> None:
        be = make_tts_backend(
            prompt_config={
                "tts_qwen3": {"enabled": True},
                "tts_rvc": {"enabled": True},
            },
            voice="Samantha",
            rate=None,
            voice_en="Samantha",
            voice_es="Mónica",
        )
        self.assertIsInstance(be, Qwen3TtsBackend)

    def test_factory_falls_to_say(self) -> None:
        be = make_tts_backend(
            prompt_config={
                "tts_qwen3": {"enabled": False},
                "tts_rvc": {"enabled": False},
            },
            voice="Samantha",
            rate=None,
            voice_en="Samantha",
            voice_es="Mónica",
        )
        self.assertIsInstance(be, LocalTTSBackend)


class Qwen3RoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_qwen3_for_tests()
        self.tmp = tempfile.TemporaryDirectory()
        self.ref = Path(self.tmp.name) / "ref.wav"
        self.ref.write_bytes(b"RIFF")  # existence only for available()
        self.txt = Path(self.tmp.name) / "ref.txt"
        self.txt.write_text("hello reference transcript", encoding="utf-8")
        self.py = Path(self.tmp.name) / "python"
        self.py.write_text("#!/bin/sh\n", encoding="utf-8")
        self.py.chmod(0o755)
        self.cfg = qwen3_config(
            {
                "tts_qwen3": {
                    "enabled": True,
                    "ref_audio": str(self.ref),
                    "ref_text_path": str(self.txt),
                    "python_path": str(self.py),
                    "fallback_rvc": False,
                }
            }
        )

    def tearDown(self) -> None:
        reset_qwen3_for_tests()
        self.tmp.cleanup()

    def test_spanish_uses_native_say(self) -> None:
        be = Qwen3TtsBackend(cfg=self.cfg, voice_es="Mónica")
        with mock.patch.object(be._say_es, "speak", return_value=True) as es:
            with mock.patch.object(be._holder, "synthesize") as syn:
                ok = be.speak("Hola, ¿cómo estás?", cancel_event=None)
        self.assertTrue(ok)
        self.assertEqual(be.last_path, "say_es")
        es.assert_called_once()
        syn.assert_not_called()

    def test_english_uses_qwen_path(self) -> None:
        be = Qwen3TtsBackend(cfg=self.cfg, voice_es="Mónica")

        def fake_syn(cfg, *, text, out):
            Path(out).write_bytes(b"FAKEWAV")
            return {"ok": True, "gen_s": 0.5, "mlx": {"active_mb": 1.0}}

        with mock.patch.object(be._holder, "synthesize", side_effect=fake_syn):
            with mock.patch.object(be, "_play_wav", return_value=True) as play:
                ok = be.speak("VEGA online. Systems nominal.", cancel_event=None)
        self.assertTrue(ok)
        self.assertEqual(be.last_path, "qwen3_en")
        play.assert_called_once()

    def test_failure_before_play_falls_back_once(self) -> None:
        be = Qwen3TtsBackend(cfg=self.cfg, voice="Samantha")
        with mock.patch.object(
            be._holder, "synthesize", side_effect=RuntimeError("boom")
        ):
            with mock.patch.object(be._say_en, "speak", return_value=True) as say:
                with mock.patch.object(be, "_play_wav") as play:
                    ok = be.speak("Hello there.", cancel_event=None)
        self.assertTrue(ok)
        self.assertEqual(be.last_path, "say_fallback")
        say.assert_called_once()
        play.assert_not_called()

    def test_cancel_skips_fallback(self) -> None:
        be = Qwen3TtsBackend(cfg=self.cfg)
        ev = threading.Event()
        ev.set()
        with mock.patch.object(be._holder, "synthesize") as syn:
            with mock.patch.object(be._say_en, "speak") as say:
                ok = be.speak("Hello there.", cancel_event=ev)
        self.assertFalse(ok)
        syn.assert_not_called()
        say.assert_not_called()


if __name__ == "__main__":
    unittest.main()
