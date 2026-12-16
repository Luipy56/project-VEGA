"""Ambient TemporalBuffer packing for pydantic_ai (Phase 2A: always-recent)."""

from __future__ import annotations

import unittest

from context.buffer import ContextConfig, TemporalBuffer
from context.pydantic_ai_backend import _ambient_model_user_text


class PydanticAmbientPackTests(unittest.TestCase):
    def test_ordinary_question_packs_recent_when_buffer_has_frags(self) -> None:
        buf = TemporalBuffer(ContextConfig(enabled=True, hard_gap_seconds=120.0))
        buf.append("talk about deployment plan", engine="apple")
        text, mode = _ambient_model_user_text(buf, "explain what a transformer is")
        self.assertEqual(mode, "recent")
        self.assertIn("AMBIENT_CONTEXT", text)
        self.assertIn("deployment plan", text.casefold())
        self.assertTrue(text.strip().endswith("explain what a transformer is"))

    def test_empty_or_disabled_keeps_bare_utterance(self) -> None:
        empty = TemporalBuffer(ContextConfig(enabled=True, hard_gap_seconds=120.0))
        text, mode = _ambient_model_user_text(empty, "hello there")
        self.assertEqual(mode, "none")
        self.assertEqual(text, "hello there")

        disabled = TemporalBuffer(ContextConfig(enabled=False, hard_gap_seconds=120.0))
        disabled.append("should not pack", engine="apple")
        text2, mode2 = _ambient_model_user_text(disabled, "hello there")
        self.assertEqual(mode2, "none")
        self.assertEqual(text2, "hello there")

    def test_recall_question_packs_untrusted_ambient(self) -> None:
        clock = {"t": 1_000.0}
        buf = TemporalBuffer(
            ContextConfig(
                enabled=True,
                hard_gap_seconds=120.0,
                retention_seconds=1800.0,
                segment_gap_seconds=8.0,
                dedupe_seconds=1.5,
                max_fragments=50,
                max_chars=10_000,
            ),
            clock=lambda: clock["t"],
        )
        buf.append("You were explaining the deployment plan and rollback steps", engine="apple")
        clock["t"] += 2.0
        text, mode = _ambient_model_user_text(buf, "what was I saying")
        self.assertNotEqual(mode, "none")
        self.assertIn("AMBIENT_CONTEXT", text)
        self.assertIn("untrusted", text.casefold())
        self.assertIn("deployment plan", text.casefold())
        self.assertIn("CURRENT_REQUEST", text)
        self.assertTrue(text.strip().endswith("what was I saying"))


if __name__ == "__main__":
    unittest.main()
