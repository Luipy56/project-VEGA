#!/usr/bin/env python3
"""Offline regression for Core experimental gates (Phase 2B.2)."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class SegmentTests(unittest.TestCase):
    def test_under_180_stays_intact(self) -> None:
        from context.speech_segment import segment_speech

        a = (
            "I do not have memory of past conversations or "
            "personal details beyond the current session."
        )
        self.assertLessEqual(len(a), 180)
        self.assertEqual(segment_speech(a), [a])

        b = (
            "Docker Compose is a tool for defining and running "
            "multi-container Docker applications using a YAML file."
        )
        self.assertLessEqual(len(b), 180)
        self.assertEqual(segment_speech(b), [b])

    def test_uat_examples_not_split_mid_sentence(self) -> None:
        from context.speech_segment import segment_speech

        # Exact GO examples that were wrongly split 73+16 and 72+31
        a = (
            "I do not have memory of past conversations or "
            "personal details beyond the current session."
        )
        parts = segment_speech(a, max_chars=180)
        self.assertEqual(parts, [a])
        self.assertFalse(any(p.endswith("the") and len(p) < 80 for p in parts[:-1]))

        b = (
            "Docker Compose is a tool for defining and running "
            "multi-container Docker applications using a YAML file."
        )
        parts = segment_speech(b, max_chars=180)
        self.assertEqual(parts, [b])

    def test_long_splits_on_sentences(self) -> None:
        from context.speech_segment import segment_speech

        text = (
            "Your Mac has about thirty six gigabytes of memory available right now. "
            "Pressure is normal and used percent is near fifty. "
            "I can check processes next if you want more detail about memory hogs on the system today."
        )
        long = (text + " ") * 3
        parts = segment_speech(long, max_chars=180)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p) <= 220 for p in parts))
        self.assertTrue(all(len(p) >= 40 or p == parts[-1] for p in parts[:-1]))

    def test_complete_sentence_up_to_220_stays_intact(self) -> None:
        from context.speech_segment import segment_speech

        sentence = (
            "VEGA Core Experimental keeps complete sentences together for natural "
            "speech on this isolated experimental worktree used only during offline "
            "UAT checks of the local voice path on this development machine."
        )
        self.assertGreaterEqual(len(sentence), 190)
        self.assertLessEqual(len(sentence), 220)
        parts = segment_speech(sentence, max_chars=180)
        self.assertEqual(parts, [sentence])
        self.assertFalse(any(p.strip() == "development machine." for p in parts))

    def test_long_text_avoids_tiny_residual(self) -> None:
        from context.speech_segment import segment_speech

        text = (
            "VEGA Core Experimental keeps complete sentences together for natural "
            "speech on this isolated experimental worktree used only during offline "
            "checks on this development machine. Then it continues with another "
            "clause, and more words so wrapping is required beyond the hard sentence "
            "cap of two hundred twenty characters for a single spoken unit."
        )
        self.assertGreater(len(text), 220)
        parts = segment_speech(text, max_chars=180)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p) <= 220 for p in parts))
        self.assertFalse(any(len(p) < 40 for p in parts))
        rebuilt = " ".join(parts)
        self.assertIn("development machine.", rebuilt)


class BackendGateTests(unittest.TestCase):
    def test_backend_name_env(self) -> None:
        os.environ["VEGA_AGENT_BACKEND"] = "vega_core"
        from context.agent_local_client import agent_backend_name

        self.assertEqual(
            agent_backend_name({"agent": {"backend": "pydantic_ai"}}), "vega_core"
        )

    def test_core_import(self) -> None:
        from context.vega_core_backend import core_import_ok

        ok, detail = core_import_ok()
        self.assertTrue(ok, detail)


class AmbientAdapterTests(unittest.TestCase):
    def test_real_temporal_buffer_list(self) -> None:
        from context.buffer import ContextConfig, TemporalBuffer
        from context.retrieve import retrieve_last_segments

        buf = TemporalBuffer(ContextConfig(enabled=True, retention_seconds=1800))
        buf.append("my favorite color is blue", engine="typed")
        buf.append("unrelated ambient line", engine="always")
        frags = buf.list()
        self.assertEqual(len(frags), 2)
        selected = retrieve_last_segments(frags, k=6)
        self.assertEqual(len(selected), 2)
        with self.assertRaises(TypeError):
            iter(buf)  # product buffer is not iterable

    def test_clear_and_expire(self) -> None:
        from context.buffer import ContextConfig, TemporalBuffer

        clock = {"t": 1000.0}

        def now() -> float:
            return clock["t"]

        buf = TemporalBuffer(
            ContextConfig(enabled=True, retention_seconds=10.0),
            clock=now,
        )
        buf.append("old", engine="typed")
        clock["t"] = 1030.0
        buf.append("new", engine="typed")  # expires old
        texts = [f.text for f in buf.list()]
        self.assertEqual(texts, ["new"])
        buf.clear()
        self.assertEqual(buf.list(), [])


class SilentJsonTests(unittest.TestCase):
    def test_silent_turn_releases_speech_wait(self) -> None:
        from context.tts_local import get_speech_queue
        from context.vega_core_backend import _complete_silent_speech_turn

        q = get_speech_queue()
        snap = q.snapshot()
        epoch = int(snap.get("epoch") or 0)
        _complete_silent_speech_turn()
        reason = q.wait_turn_drain(epoch=epoch, timeout=1.0)
        self.assertIn(reason, {"silent_no_audio", "complete"})

    def test_empty_object_is_silent_ok(self) -> None:
        sys.path.insert(0, str(ROOT / "experiments" / "phase2b" / "vega_core"))
        from core import VegaCore

        core = VegaCore(execute_allowed=False)
        res = core.turn(
            "Oye no digas nada",
            provider=lambda messages, meta: "{}",
        )
        self.assertTrue(res.ok)
        self.assertTrue(res.silent)
        self.assertIsNone(res.speech)
        self.assertNotEqual(res.validation_error, "empty_turn")


class TtsChannelTests(unittest.TestCase):
    def test_short_spanish_is_detected(self) -> None:
        from context.output_policy import looks_non_english_prose
        from context.vega_core_backend import _english_gate

        self.assertTrue(looks_non_english_prose("Hola. Estoy bien."))
        self.assertFalse(looks_non_english_prose("Hello. I am fine."))
        speech, display, blocked = _english_gate(
            "Hola. Estoy bien.", "Hola. Estoy bien.", {"ui": {"assistant_language": "en"}}
        )
        self.assertTrue(blocked)
        self.assertIn("English", speech or "")
        self.assertEqual(speech, display)

    def test_prefer_english_display(self) -> None:
        from context.vega_core_backend import _tts_speak_text

        speak, reason = _tts_speak_text(
            "De noche es el período del día.",
            "Night is the period of the day.",
        )
        self.assertEqual(speak, "Night is the period of the day.")
        self.assertEqual(reason, "prefer_english_display")

    def test_missing_speech_is_not_promoted_from_display(self) -> None:
        from context.vega_core_backend import _tts_speak_text

        speak, reason = _tts_speak_text(None, "NEBULA")
        self.assertEqual(speak, "")
        self.assertEqual(reason, "display_only")
        speak, reason = _tts_speak_text("", "NEBULA")
        self.assertEqual((speak, reason), ("", "display_only"))

    def test_display_only_and_silent_enqueue_nothing(self) -> None:
        from context.vega_core_backend import _speak_segments

        display_only = _speak_segments(
            text=None,
            display="NEBULA",
            user_text="show the code",
            cancel_event=None,
            kind_prefix="final_",
            prompt_config={"tts": {"enabled": True}},
        )
        self.assertEqual(display_only.get("segments"), 0)
        self.assertEqual(display_only.get("display_only"), "NEBULA")
        self.assertEqual(display_only.get("speak_reason"), "display_only")
        self.assertFalse(display_only.get("tts_enabled"))

        silent = _speak_segments(
            text=None,
            display=None,
            user_text="say nothing",
            cancel_event=None,
            kind_prefix="final_",
            prompt_config={"tts": {"enabled": True}},
        )
        self.assertEqual(silent.get("segments"), 0)
        self.assertEqual(silent.get("speak_reason"), "silent")
        self.assertNotIn("display_only", silent)


if __name__ == "__main__":
    raise SystemExit(unittest.main())
