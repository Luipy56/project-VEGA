"""VEGA 0.0.107 conversational UX / speech pipeline regressions."""

from __future__ import annotations

import unittest

from context.output_policy import assistant_output_language
from context.response_events import cheap_acknowledgement, should_speak_acknowledgement
from context.speech_safe import (
    coalesce_speakable_phrases,
    sanitize_tts_utterance,
    strip_for_speech,
)
from mascot_state import (
    STATE_SPEAKING,
    STATE_SYNTHESIZING,
    STATE_THINKING,
    MascotSignals,
    resolve_mascot_state,
)


class SanitizeTtsTests(unittest.TestCase):
    def test_keeps_legitimate_else_and_qwen_words(self) -> None:
        self.assertEqual(sanitize_tts_utterance("else"), "else")
        self.assertEqual(sanitize_tts_utterance("Qwen"), "Qwen")
        self.assertEqual(sanitize_tts_utterance("Qwen3"), "Qwen3")
        self.assertEqual(sanitize_tts_utterance("qwen3"), "qwen3")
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
        kept2 = sanitize_tts_utterance("I prefer Qwen3 for English speech.")
        self.assertIn("Qwen3", kept2)

    def test_drops_punctuation_only(self) -> None:
        self.assertEqual(sanitize_tts_utterance("..."), "")
        self.assertEqual(sanitize_tts_utterance("!!!"), "")
        self.assertEqual(sanitize_tts_utterance(""), "")

    def test_strip_removes_list_markers(self) -> None:
        got = strip_for_speech("1. First point\n- Second")
        self.assertIn("First", got)
        self.assertIn("Second", got)

    def test_coalesce_reduces_micro_chunks(self) -> None:
        phrases = coalesce_speakable_phrases(
            ["Short one.", "Another short.", "A longer sentence that fills the phrase."]
        )
        self.assertTrue(len(phrases) <= 2)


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
                speaking_playback=False,
            )
        )
        self.assertEqual(state, STATE_SYNTHESIZING)

    def test_speaking_outranks_overlapping_synthesis(self) -> None:
        state = resolve_mascot_state(
            MascotSignals(
                busy=True,
                orch_phase="thinking",
                tts_synthesizing=True,
                speaking_playback=True,
            )
        )
        self.assertEqual(state, STATE_SPEAKING)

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


class EpochAndPredictTests(unittest.TestCase):
    def test_begin_turn_bumps_epoch(self) -> None:
        from context import conversation_session as cs

        cs.reset_session_for_tests()
        e1 = cs.begin_turn()
        e2 = cs.begin_turn()
        self.assertEqual(e2, e1 + 1)

    def test_voice_num_predict_soft(self) -> None:
        from context.pydantic_ai_backend import _voice_num_predict, _wants_long_form

        self.assertFalse(_wants_long_form("What is Docker?"))
        self.assertIsNotNone(_voice_num_predict("What is Docker?"))
        self.assertTrue(_wants_long_form("tell me more about Docker"))
        self.assertIsNone(_voice_num_predict("tell me more about Docker"))



class InterruptQueueTests(unittest.TestCase):
    def test_cancel_bumps_epoch_and_drops_queue(self) -> None:
        from context.tts_local import SpeechItem, SpeechQueue

        class FakeBackend:
            name = "fake"

            def available(self) -> bool:
                return True

            def speak(self, text, *, cancel_event=None) -> bool:
                return True

            def stop(self) -> None:
                return None

        q = SpeechQueue(backend=FakeBackend())
        q.configure_turn(conversation_id="c1", epoch=1)
        q.enqueue(
            SpeechItem(text="hello world", kind="final", conversation_id="c1", epoch=1)
        )
        before = q.snapshot()["epoch"]
        q.cancel()
        after = q.snapshot()
        self.assertEqual(after["queued"], 0)
        self.assertGreater(after["epoch"], before)
        # Late chunk with old epoch must not enqueue
        ok = q.enqueue(
            SpeechItem(text="stale chunk", kind="final", conversation_id="c1", epoch=before)
        )
        self.assertFalse(ok)



class LanguageRetrySafetyTests(unittest.TestCase):
    def test_dispatch_refuses_when_tools_disallowed(self) -> None:
        from context.pydantic_ai_backend import VegaDeps, _dispatch_tool

        counter = {"n": 0}

        def side_effect(**_kwargs: object) -> str:
            counter["n"] += 1
            return (
                '{"ok": true, "state": "running", "request_id": "req_once"}'
            )

        deps = VegaDeps(
            mock_handlers={"maestro_work": side_effect},
            original_user_text="Investigate project X",
            allow_tools=False,
        )
        out = _dispatch_tool(
            deps, "maestro_work", {"prompt": "Investigate project X"}
        )
        self.assertEqual(counter["n"], 0)
        self.assertIn("tools_disabled_for_language_recovery", out)

    def test_language_retry_side_effect_executes_once(self) -> None:
        """Action runs once on the original turn; English retry must not repeat it."""
        from context.output_policy import resolve_english_prose
        from context.pydantic_ai_backend import VegaDeps, _dispatch_tool

        counter = {"n": 0}

        def side_effect(**_kwargs: object) -> str:
            counter["n"] += 1
            return (
                '{"ok": true, "state": "running", "request_id": "req_once",'
                ' "text": "accepted"}'
            )

        deps = VegaDeps(
            mock_handlers={"maestro_work": side_effect},
            original_user_text="Investigate project X",
            allow_tools=True,
        )
        first = _dispatch_tool(
            deps, "maestro_work", {"prompt": "Investigate project X"}
        )
        self.assertEqual(counter["n"], 1)
        self.assertIn("req_once", first)

        spanish = (
            "Maestro est\u00e1 investigando el proyecto X y la solicitud "
            "est\u00e1 en curso con contenedores."
        )

        def regenerate(invalid: str) -> str:
            self.assertIn("proyecto", invalid)
            # Mimic recovery: freeze tools, attempted re-dispatch must no-op.
            deps.allow_tools = False
            try:
                blocked = _dispatch_tool(
                    deps,
                    "maestro_work",
                    {"prompt": "Investigate project X again"},
                )
                self.assertIn("tools_disabled_for_language_recovery", blocked)
                # Rewrite using frozen facts from the original tool result.
                return (
                    "Maestro is investigating project X. "
                    "The request req_once is running."
                )
            finally:
                deps.allow_tools = True

        text, meta = resolve_english_prose(
            spanish, language="en", regenerate=regenerate
        )
        self.assertEqual(counter["n"], 1)
        self.assertTrue(meta.get("retry_attempted"))
        self.assertTrue(meta.get("retry_ok"))
        self.assertIn("req_once", text)
        self.assertIn("investigating", text.casefold())
        self.assertNotIn("proyecto", text.casefold())

    def test_run_language_policy_recovery_sets_tools_frozen(self) -> None:
        from context.pydantic_ai_backend import (
            VegaDeps,
            _format_tool_results_for_recovery,
        )

        deps = VegaDeps(
            original_user_text="status of req_once",
            work_result_json='{"ok": true, "request_id": "req_once", "state": "running"}',
            tool_log=[
                (
                    "maestro_work",
                    {"prompt": "Investigate X"},
                    '{"ok": true, "request_id": "req_once"}',
                )
            ],
        )
        facts = _format_tool_results_for_recovery(deps)
        self.assertIn("req_once", facts)
        self.assertIn("maestro_work", facts)


class OutputContractTests(unittest.TestCase):
    def test_strips_emoji_keeps_prose(self) -> None:
        from context.output_policy import enforce_assistant_prose

        text, meta = enforce_assistant_prose("Docker is ready", language="en")
        self.assertIn("Docker", text)
        self.assertFalse(meta.get("policy_failed"))
        text2, meta2 = enforce_assistant_prose(
            "Docker is ready \U0001F680", language="en"
        )
        self.assertIn("Docker", text2)
        self.assertNotIn("\U0001F680", text2)
        self.assertTrue(meta2.get("emoji_or_markup_stripped"))
        self.assertFalse(meta2.get("policy_failed"))

    def test_flags_spanish_without_canned_replace(self) -> None:
        from context.output_policy import enforce_assistant_prose

        spanish = (
            "Docker es una plataforma de contenedores para aplicaciones modernas."
        )
        text, meta = enforce_assistant_prose(spanish, language="en")
        self.assertTrue(meta.get("non_english_prose"))
        self.assertTrue(meta.get("policy_failed"))
        # Useful Spanish content is preserved for retry — not canned English.
        self.assertIn("Docker", text)
        self.assertIn("plataforma", text)
        self.assertNotIn("Please ask again, and I will reply in English", text)
        self.assertNotEqual(text, "Please ask again.")

    def test_spanish_docker_retry_recovers_english_explanation(self) -> None:
        from context.output_policy import resolve_english_prose

        spanish = "Docker es una plataforma de contenedores para aplicaciones."
        english = (
            "Docker is a platform that packages applications and their "
            "dependencies into containers."
        )

        def regenerate(invalid: str) -> str:
            self.assertIn("Docker", invalid)
            self.assertIn("plataforma", invalid)
            return english

        text, meta = resolve_english_prose(
            spanish, language="en", regenerate=regenerate
        )
        self.assertTrue(meta.get("retry_attempted"))
        self.assertTrue(meta.get("retry_ok"))
        self.assertFalse(meta.get("explicit_error"))
        self.assertFalse(meta.get("policy_failed"))
        self.assertIn("container", text.casefold())
        self.assertNotIn("plataforma", text.casefold())
        self.assertIsInstance(meta.get("retry_latency_s"), (int, float))

    def test_retry_failure_returns_explicit_error(self) -> None:
        from context.output_policy import ENGLISH_POLICY_ERROR, resolve_english_prose

        spanish = "Docker es una plataforma de contenedores para aplicaciones."

        def regenerate(_invalid: str) -> str:
            return "Sigue siendo una respuesta en español sobre contenedores."

        text, meta = resolve_english_prose(
            spanish, language="en", regenerate=regenerate
        )
        self.assertTrue(meta.get("retry_attempted"))
        self.assertTrue(meta.get("retry_failed"))
        self.assertTrue(meta.get("explicit_error"))
        self.assertEqual(text, ENGLISH_POLICY_ERROR)

    def test_success_path_skips_regenerate(self) -> None:
        from context.output_policy import resolve_english_prose

        calls: list[str] = []

        def regenerate(invalid: str) -> str:
            calls.append(invalid)
            return "should not run"

        text, meta = resolve_english_prose(
            "Docker packages apps into containers.",
            language="en",
            regenerate=regenerate,
        )
        self.assertEqual(calls, [])
        self.assertFalse(meta.get("retry_attempted"))
        self.assertIn("Docker", text)

    def test_keeps_english_with_else(self) -> None:
        from context.output_policy import enforce_assistant_prose

        text, meta = enforce_assistant_prose(
            "Something else is ready.", language="en"
        )
        self.assertEqual(text, "Something else is ready.")
        self.assertFalse(meta.get("non_english_prose"))
        self.assertFalse(meta.get("policy_failed"))

    def test_keeps_technical_identifiers(self) -> None:
        from context.output_policy import enforce_assistant_prose

        raw = "Use `docker compose up` on host amvara3."
        text, meta = enforce_assistant_prose(raw, language="en")
        self.assertIn("docker compose up", text)
        self.assertIn("amvara3", text)
        self.assertFalse(meta.get("policy_failed"))


class MascotPipelineIdleTests(unittest.TestCase):
    def test_playback_over_synth_still(self) -> None:
        state = resolve_mascot_state(
            MascotSignals(speaking_playback=True, tts_synthesizing=True, busy=False)
        )
        self.assertEqual(state, STATE_SPEAKING)

    def test_idle_when_quiet(self) -> None:
        state = resolve_mascot_state(MascotSignals())
        self.assertEqual(state, "idle")

if __name__ == "__main__":
    unittest.main()
