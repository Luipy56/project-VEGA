"""VEGA 0.0.107 conversational UX / speech pipeline regressions."""

from __future__ import annotations

import unittest

from context.output_policy import assistant_output_language
from context.response_events import cheap_acknowledgement, should_speak_acknowledgement
from context.speech_safe import sanitize_tts_utterance, strip_for_speech
from mascot_state import (
    STATE_SPEAKING,
    STATE_SYNTHESIZING,
    STATE_THINKING,
    MascotSignals,
    resolve_mascot_state,
)


class SanitizeTtsTests(unittest.TestCase):
    def test_drops_orphan_else_and_qwen_tokens(self) -> None:
        self.assertEqual(sanitize_tts_utterance("else"), "")
        self.assertEqual(sanitize_tts_utterance("Qwen"), "")
        self.assertEqual(sanitize_tts_utterance("qwen3"), "")
        self.assertIn("Docker", sanitize_tts_utterance("Docker is a container runtime."))


    def test_preserves_else_and_qwen_in_sentences(self) -> None:
        self.assertEqual(
            sanitize_tts_utterance("something else entirely."),
            "something else entirely.",
        )
        self.assertEqual(
            sanitize_tts_utterance("Use anything else you need."),
            "Use anything else you need.",
        )
        kept = sanitize_tts_utterance("The Qwen3 model sounds good.")
        self.assertIn("Qwen3", kept)
        self.assertIn("model", kept)
        kept2 = sanitize_tts_utterance("I prefer Qwen3 for English speech.")
        self.assertIn("Qwen3", kept2)

    def test_strip_removes_list_markers(self) -> None:
        got = strip_for_speech("1. First point\n- Second")
        self.assertIn("First", got)
        self.assertIn("Second", got)


class AcknowledgementTests(unittest.TestCase):
    def test_simple_question_skips_ack(self) -> None:
        self.assertFalse(should_speak_acknowledgement("What is Docker?"))
        self.assertEqual(cheap_acknowledgement("What is Docker?"), "")
        self.assertEqual(cheap_acknowledgement("¿qué es Docker?"), "")

    def test_maestro_wait_gets_contextual_ack(self) -> None:
        self.assertTrue(should_speak_acknowledgement("Investigate Helio-3"))
        self.assertIn("Maestro", cheap_acknowledgement("Investigate Helio-3"))
        self.assertNotEqual(cheap_acknowledgement("Investigate Helio-3"), "On it.")


class OutputPolicyTests(unittest.TestCase):
    def test_default_english(self) -> None:
        self.assertEqual(assistant_output_language({}), "en")
        self.assertEqual(
            assistant_output_language({"ui": {"assistant_language": "en"}}), "en"
        )


class MascotSynthTests(unittest.TestCase):
    def test_synthesizing_outranks_thinking(self) -> None:
        state = resolve_mascot_state(
            MascotSignals(
                busy=True,
                orch_phase="thinking",
                tts_synthesizing=True,
                speaking_playback=True,
            )
        )
        self.assertEqual(state, STATE_SYNTHESIZING)

    def test_speaking_when_audible(self) -> None:
        state = resolve_mascot_state(
            MascotSignals(speaking_playback=True, tts_synthesizing=False)
        )
        self.assertEqual(state, STATE_SPEAKING)

    def test_thinking_while_llm_only(self) -> None:
        state = resolve_mascot_state(
            MascotSignals(busy=True, orch_phase="thinking")
        )
        self.assertEqual(state, STATE_THINKING)


if __name__ == "__main__":
    unittest.main()
