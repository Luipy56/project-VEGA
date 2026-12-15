"""Unit tests for experimental DOOM VEGA RVC adapter (no MLX required)."""

from __future__ import annotations

import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.tts_local import LocalTTSBackend
from context.tts_rvc import (
    DoomRvcBackend,
    make_tts_backend,
    reset_rvc_for_tests,
    rvc_config,
    rvc_enabled,
)
from context.speech_scheduler import TTSConfig


class RvcFlagTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev = os.environ.get("VEGA_TTS_RVC")
        os.environ.pop("VEGA_TTS_RVC", None)
        reset_rvc_for_tests()

    def tearDown(self) -> None:
        if self._prev is None:
            os.environ.pop("VEGA_TTS_RVC", None)
        else:
            os.environ["VEGA_TTS_RVC"] = self._prev
        reset_rvc_for_tests()

    def test_disabled_by_default(self) -> None:
        self.assertFalse(rvc_enabled(None))
        self.assertFalse(rvc_enabled({}))
        self.assertFalse(rvc_enabled({"tts_rvc": {"enabled": False}}))

    def test_enabled_via_config(self) -> None:
        self.assertTrue(rvc_enabled({"tts_rvc": {"enabled": True}}))

    def test_env_overrides_config(self) -> None:
        os.environ["VEGA_TTS_RVC"] = "0"
        self.assertFalse(rvc_enabled({"tts_rvc": {"enabled": True}}))
        os.environ["VEGA_TTS_RVC"] = "1"
        self.assertTrue(rvc_enabled({"tts_rvc": {"enabled": False}}))

    def test_factory_returns_say_when_disabled(self) -> None:
        be = make_tts_backend(
            prompt_config={"tts_rvc": {"enabled": False}},
            voice="Samantha",
            rate=None,
            voice_en="Samantha",
            voice_es="Mónica",
        )
        self.assertIsInstance(be, LocalTTSBackend)
        self.assertEqual(be.name, "macos_say")

    def test_prosody_b_rate_default(self) -> None:
        cfg = rvc_config({"tts_rvc": {"enabled": True}})
        self.assertEqual(cfg["say_rate_en"], 160)
        be = make_tts_backend(
            prompt_config={"tts_rvc": {"enabled": True}},
            voice="Daniel",
            rate=None,
            voice_en="Daniel",
            voice_es="Mónica",
        )
        self.assertIsInstance(be, DoomRvcBackend)
        self.assertEqual(be.rate_en, 160)
        # Spanish path keeps scheduler rate (None), not forced to 160.
        self.assertIsNone(be.rate_es)

    def test_prosody_b_rate_override(self) -> None:
        be = make_tts_backend(
            prompt_config={"tts_rvc": {"enabled": True, "say_rate_en": 145}},
            voice="Daniel",
            rate=175,
            voice_en="Daniel",
            voice_es="Mónica",
        )
        assert isinstance(be, DoomRvcBackend)
        self.assertEqual(be.rate_en, 145)
        self.assertEqual(be.rate_es, 175)

    def test_factory_returns_rvc_when_enabled(self) -> None:
        be = make_tts_backend(
            prompt_config={"tts_rvc": {"enabled": True}},
            voice="Samantha",
            rate=None,
            voice_en="Samantha",
            voice_es="Mónica",
        )
        self.assertIsInstance(be, DoomRvcBackend)
        self.assertEqual(be.name, "doom_vega_rvc")

    def test_tts_config_carries_prompt_and_flag(self) -> None:
        cfg = TTSConfig.from_prompt_config(
            {
                "tts": {"enabled": True, "voice_en": "Daniel"},
                "tts_rvc": {"enabled": True, "index_rate": 0.7},
            }
        )
        self.assertTrue(cfg.enabled)
        self.assertTrue(cfg.rvc_enabled)
        self.assertIsNotNone(cfg.prompt_config)
        assert cfg.prompt_config is not None
        self.assertEqual(rvc_config(cfg.prompt_config)["index_rate"], 0.7)


class DoomRvcRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_rvc_for_tests()
        self.cfg = rvc_config({"tts_rvc": {"enabled": True}})

    def tearDown(self) -> None:
        reset_rvc_for_tests()

    def test_spanish_uses_native_say_not_rvc(self) -> None:
        be = DoomRvcBackend(cfg=self.cfg, voice_es="Mónica", voice_en_source="Daniel")
        with mock.patch.object(be._say_es, "speak", return_value=True) as es_speak:
            with mock.patch.object(be._holder, "convert_file") as convert:
                with mock.patch.object(be._say_en, "speak") as en_speak:
                    ok = be.speak("Hola, explica qué es un túnel SSH.")
        self.assertTrue(ok)
        self.assertEqual(be.last_path, "say_es")
        es_speak.assert_called_once()
        convert.assert_not_called()
        en_speak.assert_not_called()

    def test_english_uses_rvc_then_play(self) -> None:
        be = DoomRvcBackend(cfg=self.cfg, voice_es="Mónica", voice_en_source="Daniel")

        def fake_convert(cfg, *, inp, out):  # noqa: ANN001
            out.write_bytes(b"RIFF")
            return 0.01

        with mock.patch("context.tts_rvc._say_to_wav") as say_wav:
            with mock.patch.object(be._holder, "convert_file", side_effect=fake_convert):
                with mock.patch.object(be, "_play_wav", return_value=True) as play:
                    with mock.patch.object(be._say_en, "speak") as en_speak:
                        ok = be.speak("VEGA online. Systems nominal.")
        self.assertTrue(ok)
        self.assertEqual(be.last_path, "rvc_en")
        say_wav.assert_called_once()
        play.assert_called_once()
        en_speak.assert_not_called()

    def test_rvc_failure_falls_back_once_no_double_play(self) -> None:
        be = DoomRvcBackend(cfg=self.cfg, voice_es="Mónica", voice_en_source="Daniel")
        with mock.patch("context.tts_rvc._say_to_wav"):
            with mock.patch.object(
                be._holder, "convert_file", side_effect=RuntimeError("boom")
            ):
                with mock.patch.object(be, "_play_wav") as play:
                    with mock.patch.object(be._say_en, "speak", return_value=True) as en:
                        ok = be.speak("Mission update complete.")
        self.assertTrue(ok)
        self.assertEqual(be.last_path, "say_fallback")
        self.assertIn("RuntimeError", be.last_error or "")
        play.assert_not_called()
        en.assert_called_once()

    def test_cancel_skips_play_after_convert(self) -> None:
        be = DoomRvcBackend(cfg=self.cfg, voice_en_source="Daniel")
        cancel = threading.Event()

        def fake_convert(cfg, *, inp, out):  # noqa: ANN001
            cancel.set()
            out.write_bytes(b"RIFF")
            return 0.01

        with mock.patch("context.tts_rvc._say_to_wav"):
            with mock.patch.object(be._holder, "convert_file", side_effect=fake_convert):
                with mock.patch.object(be, "_play_wav") as play:
                    with mock.patch.object(be._say_en, "speak") as en:
                        ok = be.speak("Systems nominal.", cancel_event=cancel)
        self.assertFalse(ok)
        play.assert_not_called()
        en.assert_not_called()


class SchedulerWiringTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev = os.environ.get("VEGA_TTS_RVC")
        self._tts = os.environ.get("VEGA_TTS")
        os.environ["VEGA_TTS"] = "1"
        os.environ.pop("VEGA_TTS_RVC", None)

    def tearDown(self) -> None:
        for key, prev in (("VEGA_TTS_RVC", self._prev), ("VEGA_TTS", self._tts)):
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev

    def test_scheduler_uses_factory(self) -> None:
        from context.speech_scheduler import SpeechScheduler
        from context.tts_local import SpeechQueue

        q = SpeechQueue()
        with mock.patch(
            "context.tts_qwen3.make_tts_backend",
            return_value=LocalTTSBackend(voice="Daniel"),
        ) as factory:
            with mock.patch(
                "listen.listening_gate.configure_listening_gate_from_tts_config"
            ):
                sched = SpeechScheduler(
                    user_text="Hello VEGA",
                    conversation_id="c1",
                    turn_id="t1",
                    epoch=1,
                    cfg=TTSConfig.from_prompt_config(
                        {
                            "tts": {"enabled": True},
                            "tts_rvc": {"enabled": False},
                        }
                    ),
                    queue=q,
                )
                sched.cancel()
        factory.assert_called_once()


if __name__ == "__main__":
    unittest.main()
