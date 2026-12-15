"""Ambient TemporalBuffer packing for pydantic_ai recall turns (Phase 2.5)."""

from __future__ import annotations

import unittest

from context.buffer import ContextConfig, TemporalBuffer
from context.pydantic_ai_backend import _ambient_model_user_text


class PydanticAmbientPackTests(unittest.TestCase):
    def test_ordinary_question_keeps_bare_utterance(self) -> None:
        buf = TemporalBuffer(ContextConfig(enabled=True, hard_gap_seconds=120.0))
        buf.append("talk about deployment plan", engine="apple")
        text, mode = _ambient_model_user_text(buf, "explain what a transformer is")
        self.assertEqual(text, "explain what a transformer is")
        self.assertEqual(mode, "none")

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
