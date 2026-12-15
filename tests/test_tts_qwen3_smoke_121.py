#!/usr/bin/env python3
"""VEGA 0.0.121: real Qwen3-TTS integration smoke (not FakeSpeech / not Apple say).

Default mode synthesizes a short WAV and verifies the playback lifecycle with
afplay mocked so unattended runs stay silent. Set VEGA_TTS_QWEN3_LIVE_PLAY=1
to exercise real afplay (audible).
"""

from __future__ import annotations

import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

from main import load_config
from context.tts_local import LocalTTSBackend
from context.tts_qwen3 import (
    DEFAULT_MODEL_ID,
    Qwen3TtsBackend,
    make_tts_backend,
    qwen3_config,
    qwen3_enabled,
    reset_qwen3_for_tests,
)

REQUIRED_MODEL_ID = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit"
REQUIRED_REF_STEM = "excerpt_01b_v1"
SMOKE_TEXT = "VEGA Qwen3 voice check. Systems nominal."


def _artifact_dir() -> Path:
    root = Path(__file__).resolve().parents[1]
    out = root / "logs" / "tts-smoke"
    out.mkdir(parents=True, exist_ok=True)
    return out


class Qwen3RealVoiceSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        reset_qwen3_for_tests()
        # tests/__init__.py sets VEGA_TEST_MODE=1, which makes load_config() skip
        # config.local.toml. That leaves [tts_qwen3] enabled=false from config.toml
        # and make_tts_backend falls through to Apple `say` — the failure mode this
        # smoke exists to catch. Clear test-mode only for the approved-voice load.
        cls._prev_test_mode = os.environ.get("VEGA_TEST_MODE")
        os.environ.pop("VEGA_TEST_MODE", None)
        cls.cfg = load_config().raw
        cls.qcfg = qwen3_config(cls.cfg)
        cls.ref_audio = Path(str(cls.qcfg.get("ref_audio") or "")).expanduser()
        cls.ref_text_path = Path(str(cls.qcfg.get("ref_text_path") or "")).expanduser()
        cls.python_path = Path(str(cls.qcfg.get("python_path") or "")).expanduser()
        cls.assets_ok = (
            qwen3_enabled(cls.cfg)
            and cls.ref_audio.is_file()
            and cls.ref_text_path.is_file()
            and cls.python_path.is_file()
            and bool(cls.qcfg.get("ref_text"))
        )
        print(
            "tts.smoke.config",
            {
                "vega_test_mode_cleared": True,
                "tts_enabled": (cls.cfg.get("tts") or {}).get("enabled"),
                "qwen3_enabled": qwen3_enabled(cls.cfg),
                "model_id": cls.qcfg.get("model_id"),
                "ref_audio": str(cls.ref_audio),
                "ref_stem": cls.ref_audio.stem,
                "fallback_rvc": cls.qcfg.get("fallback_rvc"),
            },
        )

    @classmethod
    def tearDownClass(cls) -> None:
        reset_qwen3_for_tests()
        if cls._prev_test_mode is None:
            os.environ["VEGA_TEST_MODE"] = "1"
        else:
            os.environ["VEGA_TEST_MODE"] = cls._prev_test_mode

    def test_effective_config_requires_approved_qwen3_voice(self) -> None:
        self.assertTrue(
            qwen3_enabled(self.cfg),
            msg="effective config must enable tts_qwen3 (check config.local.toml)",
        )
        model_id = str(self.qcfg.get("model_id") or "")
        self.assertEqual(model_id, REQUIRED_MODEL_ID)
        self.assertEqual(model_id, DEFAULT_MODEL_ID)
        self.assertIn("1.7B-Base-8bit", model_id)
        self.assertTrue(
            self.ref_audio.is_file(),
            msg=f"missing reference wav: {self.ref_audio}",
        )
        self.assertEqual(self.ref_audio.stem, REQUIRED_REF_STEM)
        self.assertTrue(self.python_path.is_file(), msg=f"missing qwen3 python: {self.python_path}")

    def test_factory_selects_qwen3_not_say_or_fake(self) -> None:
        be = make_tts_backend(
            prompt_config=self.cfg,
            voice="Samantha",
            rate=None,
            voice_en="Samantha",
            voice_es="Mónica",
        )
        print(
            "tts.smoke.select",
            {
                "backend": getattr(be, "name", type(be).__name__),
                "type": type(be).__name__,
                "model_id": self.qcfg.get("model_id"),
                "ref_audio": str(self.ref_audio),
                "ref_stem": self.ref_audio.stem,
                "fallback_rvc_cfg": self.qcfg.get("fallback_rvc"),
                "available": getattr(be, "available", lambda: None)(),
            },
        )
        self.assertIsInstance(be, Qwen3TtsBackend)
        self.assertEqual(be.name, "qwen3_tts")
        self.assertNotIsInstance(be, LocalTTSBackend)
        self.assertNotEqual(type(be).__name__, "FakeSpeech")
        self.assertTrue(be.available())

    @unittest.skipUnless(
        os.environ.get("VEGA_TTS_QWEN3_SMOKE", "1") == "1",
        "set VEGA_TTS_QWEN3_SMOKE=1 to run real Qwen3 synthesis smoke",
    )
    def test_qwen3_synthesize_wav_and_playback_lifecycle(self) -> None:
        if not self.assets_ok:
            self.fail(
                "Qwen3 assets/config unavailable for smoke: "
                f"enabled={qwen3_enabled(self.cfg)} ref={self.ref_audio} py={self.python_path}"
            )

        # Strict smoke: never allow silent Apple/RVC substitution.
        smoke_cfg = dict(self.cfg)
        qblock = dict(smoke_cfg.get("tts_qwen3") or {})
        qblock["enabled"] = True
        qblock["fallback_rvc"] = False
        qblock["model_id"] = REQUIRED_MODEL_ID
        smoke_cfg["tts_qwen3"] = qblock

        be = make_tts_backend(
            prompt_config=smoke_cfg,
            voice="Samantha",
            rate=None,
            voice_en="Samantha",
            voice_es="Mónica",
        )
        self.assertIsInstance(be, Qwen3TtsBackend)
        assert isinstance(be, Qwen3TtsBackend)

        phases: list[str] = []
        be.set_speech_phase_callback(lambda name: phases.append(str(name)))

        # Force load + synthesize (no audible play yet).
        be._holder.ensure(be.cfg)
        wav = be.prepare_utterance(SMOKE_TEXT, announce=True)
        self.assertIsNotNone(wav, msg=f"prepare_utterance failed err={be.last_error}")
        assert wav is not None
        wav_path = Path(wav)
        self.assertTrue(wav_path.is_file())
        size = wav_path.stat().st_size
        self.assertGreater(size, 1000, msg=f"WAV too small: {size}")
        header = wav_path.read_bytes()[:4]
        self.assertEqual(header, b"RIFF")

        artifact = _artifact_dir() / "qwen3_excerpt_01b_v1_smoke.wav"
        shutil.copy2(wav_path, artifact)
        print(
            "tts.smoke.synth",
            {
                "backend": be.name,
                "model_id": be.cfg.get("model_id"),
                "ref_audio": be.cfg.get("ref_audio"),
                "gen_s": be.last_gen_s,
                "wav": str(artifact),
                "wav_bytes": artifact.stat().st_size,
                "phases": list(phases),
                "last_path": be.last_path,
                "last_error": be.last_error,
            },
        )

        live_play = os.environ.get("VEGA_TTS_QWEN3_LIVE_PLAY", "").strip() in {
            "1",
            "true",
            "yes",
            "on",
        }
        play_path = _artifact_dir() / "qwen3_excerpt_01b_v1_smoke_playcopy.wav"
        shutil.copy2(artifact, play_path)

        with mock.patch.object(be._say_en, "speak") as say_en:
            with mock.patch.object(be._say_es, "speak") as say_es:
                if live_play:
                    ok = be.play_utterance(play_path)
                    path_label = "qwen3_en_live_afplay"
                else:
                    with mock.patch.object(be, "_play_wav", return_value=True) as play:
                        ok = be.play_utterance(play_path)
                        play.assert_called_once()
                    path_label = "qwen3_en_playback_lifecycle"
                say_en.assert_not_called()
                say_es.assert_not_called()

        self.assertTrue(ok, msg=f"playback lifecycle failed err={be.last_error}")
        # prepare/play path must not have fallen back
        self.assertNotIn("say", (be.last_path or "").casefold())
        self.assertNotIn("rvc", (be.last_path or "").casefold())
        backend_type = getattr(type(be), "__name__", "")
        self.assertNotIn("fake", backend_type.casefold())
        self.assertEqual(backend_type, "Qwen3TtsBackend")
        self.assertIn("synthesizing", phases)
        self.assertIn("speaking", phases)
        print(
            "tts.smoke.playback",
            {
                "ok": ok,
                "path_label": path_label,
                "live_play": live_play,
                "backend": be.name,
                "last_path": be.last_path,
                "last_error": be.last_error,
                "phases": phases,
                "artifact": str(artifact),
            },
        )
        self.assertTrue(artifact.is_file())


if __name__ == "__main__":
    unittest.main()
