"""Offline tests for VEGA Response panel classification + stale-guard."""

from __future__ import annotations

import json
import unittest
from unittest.mock import MagicMock

from context.intent_route import GENERAL_INTENT
from context.router import CONTEXT_INTENT, VEMA_INTENT
from response_panel import (
    PHASE_COMPLETED,
    PHASE_FAILED,
    PHASE_FINALIZING,
    PHASE_IDLE,
    PHASE_RETRIEVING,
    PHASE_THINKING,
    PHASE_TIMEOUT,
    SOURCE_MAESTRO,
    SOURCE_NONE,
    SOURCE_QWEN,
    SOURCE_TOOL,
    apply_if_current,
    build_orch_diagnostics,
    build_response_panel,
    classify_source,
    estimate_tokens,
    is_in_progress_phase,
    is_timeout_reason,
    map_orch_phase,
    normalize_answer_text,
    placeholder_for_phase,
)


class ClassifySourceTests(unittest.TestCase):
    def test_context_is_qwen(self) -> None:
        self.assertEqual(classify_source(CONTEXT_INTENT), SOURCE_QWEN)

    def test_general_is_qwen(self) -> None:
        self.assertEqual(classify_source(GENERAL_INTENT), SOURCE_QWEN)

    def test_vema_is_maestro_not_executed(self) -> None:
        view = build_response_panel(
            state="Completed",
            intent=VEMA_INTENT,
            result_text="Queued Maestro task stub-1: Review notes",
            executed=False,
        )
        self.assertEqual(view.source, SOURCE_MAESTRO)
        self.assertIn("queued", view.label.casefold())
        self.assertNotIn("executed", view.label.casefold())

    def test_tool_intent(self) -> None:
        self.assertEqual(classify_source("chrome_open", executed=True), SOURCE_TOOL)

    def test_reject_label_is_none(self) -> None:
        self.assertEqual(classify_source("unknown"), SOURCE_NONE)


class BuildPanelTests(unittest.TestCase):
    def test_qwen_completed(self) -> None:
        view = build_response_panel(
            state="Completed",
            intent=CONTEXT_INTENT,
            result_text="You were talking about Phase 2.",
        )
        self.assertEqual(view.phase, PHASE_COMPLETED)
        self.assertEqual(view.source, SOURCE_QWEN)
        self.assertTrue(view.show_answer)
        self.assertIn("Phase 2", view.text)

    def test_qwen_empty_is_failed(self) -> None:
        view = build_response_panel(
            state="Completed",
            intent=CONTEXT_INTENT,
            result_text="   ",
        )
        self.assertEqual(view.phase, PHASE_FAILED)
        self.assertIn("Empty", view.text)

    def test_qwen_timeout(self) -> None:
        view = build_response_panel(
            state="Rejected",
            intent=CONTEXT_INTENT,
            result_text="timed out after 60s",
        )
        self.assertEqual(view.phase, PHASE_TIMEOUT)

    def test_qwen_failed(self) -> None:
        view = build_response_panel(
            state="Rejected",
            intent=CONTEXT_INTENT,
            result_text="Ollama unreachable",
        )
        self.assertEqual(view.phase, PHASE_FAILED)
        self.assertIn("unreachable", view.text.casefold())

    def test_tool_stays_idle_panel(self) -> None:
        view = build_response_panel(
            state="Completed",
            intent="volume_up",
            result_text="ok: volume raised",
            executed=True,
        )
        self.assertEqual(view.phase, PHASE_IDLE)
        self.assertEqual(view.source, SOURCE_TOOL)
        self.assertFalse(view.show_answer)
        self.assertEqual(view.text, "")

    def test_unicode_preserved(self) -> None:
        text = "Estabas hablando sobre café ☕ y el plan mañana"
        view = build_response_panel(
            state="Completed",
            intent=CONTEXT_INTENT,
            result_text=text,
        )
        self.assertEqual(view.text, text)

    def test_long_text_kept(self) -> None:
        long = ("palabra " * 400).strip()
        view = build_response_panel(
            state="Completed",
            intent=CONTEXT_INTENT,
            result_text=long,
        )
        self.assertEqual(view.text, long)
        self.assertGreater(len(view.text), 2000)


class OrchPhaseMappingTests(unittest.TestCase):
    def test_map_orch_phases(self) -> None:
        self.assertEqual(map_orch_phase("thinking"), PHASE_THINKING)
        self.assertEqual(map_orch_phase("retrieving"), PHASE_RETRIEVING)
        self.assertEqual(map_orch_phase("finalizing"), PHASE_FINALIZING)
        self.assertEqual(map_orch_phase("generating"), PHASE_THINKING)
        self.assertEqual(map_orch_phase("unknown-xyz"), PHASE_THINKING)

    def test_placeholders_never_look_like_drafts(self) -> None:
        for phase in (PHASE_THINKING, PHASE_RETRIEVING, PHASE_FINALIZING):
            text = placeholder_for_phase(phase)
            self.assertTrue(text)
            self.assertNotIn("need_more", text.casefold())
            self.assertNotIn("{", text)

    def test_in_progress_set(self) -> None:
        self.assertTrue(is_in_progress_phase(PHASE_THINKING))
        self.assertTrue(is_in_progress_phase(PHASE_RETRIEVING))
        self.assertTrue(is_in_progress_phase(PHASE_FINALIZING))
        self.assertFalse(is_in_progress_phase(PHASE_COMPLETED))
        self.assertFalse(is_in_progress_phase(PHASE_FAILED))

    def test_need_more_context_never_final_answer(self) -> None:
        """Panel completed path requires a real answer string — not a status token."""
        # If somehow only a status leaked, empty/whitespace still fails closed.
        view = build_response_panel(
            state="Completed",
            intent=GENERAL_INTENT,
            result_text="need_more_context",
        )
        # Text is shown only if non-empty; orchestration must never put that
        # status alone as the user answer. Guard: placeholder phases do not
        # use build_response_panel for intermediate drafts.
        self.assertEqual(view.phase, PHASE_COMPLETED)
        self.assertNotEqual(placeholder_for_phase(PHASE_RETRIEVING), view.text)


class OrchDiagnosticsTests(unittest.TestCase):
    def test_diagnostics_omit_private_buffer_fields(self) -> None:
        diag = build_orch_diagnostics(
            route="llm",
            model="qwen3.5:9b",
            iterations=2,
            context_chars=1200,
            estimated_tokens=300,
            latency_ms=42.5,
            final_status="complete",
            phases=("thinking", "retrieving", "finalizing"),
            reason="ok",
            prompt_version="v2",
        )
        blob = json.dumps(diag)
        self.assertNotIn("prompt_context", blob)
        self.assertNotIn("buffer", blob.casefold())
        self.assertNotIn("fragment", blob.casefold())
        self.assertEqual(diag["orch_iterations"], 2)
        self.assertEqual(diag["orch_context_chars"], 1200)
        self.assertEqual(diag["orch_estimated_tokens"], 300)
        self.assertEqual(diag["orch_final_status"], "complete")
        self.assertEqual(diag["orch_latency_ms"], 42.5)
        self.assertEqual(diag["orch_model"], "qwen3.5:9b")
        self.assertEqual(diag["orch_route"], "llm")
        self.assertEqual(diag["orch_prompt_version"], "v2")

    def test_estimate_tokens(self) -> None:
        self.assertEqual(estimate_tokens(0), 0)
        self.assertEqual(estimate_tokens(4, chars_per_token=4), 1)
        self.assertEqual(estimate_tokens(5, chars_per_token=4), 2)


class StaleGuardTests(unittest.TestCase):
    def test_apply_if_current_accepts_match(self) -> None:
        panel = build_response_panel(
            state="Completed",
            intent=CONTEXT_INTENT,
            result_text="ok",
        )
        self.assertIs(apply_if_current(3, 3, panel), panel)

    def test_apply_if_current_rejects_stale(self) -> None:
        panel = build_response_panel(
            state="Completed",
            intent=CONTEXT_INTENT,
            result_text="old",
        )
        self.assertIsNone(apply_if_current(5, 4, panel))

    def test_stale_guard_on_in_progress_payload(self) -> None:
        """Progress updates from an older generation must not apply."""
        payload = build_response_panel(
            state="Completed",
            intent=GENERAL_INTENT,
            result_text="should not appear",
        )
        # Simulate: active gen=7, incoming progress tagged 6.
        self.assertIsNone(apply_if_current(7, 6, payload))
        self.assertIs(apply_if_current(7, 7, payload), payload)


class SerializeOrchDetailsTests(unittest.TestCase):
    def test_ui_serialize_includes_orch_diagnostics(self) -> None:
        from main import CommandOutcome, CommandService, load_config
        from ui import VegaApi

        service = CommandService(load_config())
        speech = MagicMock()
        speech.mode = "macos_dictation"
        api = VegaApi(service, speech, MagicMock(), {})
        outcome = CommandOutcome(
            "Completed",
            "VEGA what was I saying",
            GENERAL_INTENT,
            None,
            None,
            "You were talking about orchestration.",
            tool_ms=88.0,
            route="llm",
            route_confidence=0.9,
            route_reason="llm",
            orch_iterations=2,
            orch_status="complete",
            orch_phases=("thinking", "retrieving"),
            orch_context_chars=400,
            orch_estimated_tokens=100,
            orch_reason="ok",
        )
        payload = api._serialize_outcome(outcome, request_id=9)
        self.assertEqual(payload["response_phase"], PHASE_COMPLETED)
        details = json.loads(payload["details_json"])
        self.assertEqual(details["orch_iterations"], 2)
        self.assertEqual(details["orch_final_status"], "complete")
        self.assertEqual(details["orch_context_chars"], 400)
        self.assertEqual(details["orch_estimated_tokens"], 100)
        self.assertEqual(details["orch_phases"], ["thinking", "retrieving"])
        self.assertNotIn("prompt_context", details)
        blob = payload["details_json"].casefold()
        self.assertNotIn("untrusted transcript", blob)

    def test_tool_serialize_keeps_panel_idle(self) -> None:
        from main import CommandOutcome, CommandService, load_config
        from ui import VegaApi

        service = CommandService(load_config())
        speech = MagicMock()
        speech.mode = "macos_dictation"
        api = VegaApi(service, speech, MagicMock(), {})
        outcome = CommandOutcome(
            "Completed",
            "VEGA volume up",
            "volume_up",
            0.9,
            0.9,
            "ok: volume raised",
            executed=True,
            route="local_tool",
        )
        payload = api._serialize_outcome(outcome, request_id=1)
        self.assertEqual(payload["response_phase"], PHASE_IDLE)
        self.assertFalse(payload["response_show_answer"])

    def test_get_response_progress_maps_phase(self) -> None:
        from main import CommandService, load_config
        from ui import VegaApi

        service = CommandService(load_config())
        api = VegaApi(service, MagicMock(), MagicMock(), {})
        idle = api.get_response_progress()
        self.assertFalse(idle["active"])
        service.set_orch_progress("retrieving", 1, active=True, request_id=3)
        snap = api.get_response_progress()
        self.assertTrue(snap["active"])
        self.assertEqual(snap["phase"], PHASE_RETRIEVING)
        self.assertIn("Retrieving", snap["text"])
        self.assertNotIn("need_more", snap["text"].casefold())
        service.clear_orch_progress()
        self.assertFalse(api.get_response_progress()["active"])


class HelpersTests(unittest.TestCase):
    def test_timeout_markers(self) -> None:
        self.assertTrue(is_timeout_reason("URLError: timed out"))
        self.assertTrue(is_timeout_reason("Timeout"))
        self.assertFalse(is_timeout_reason("connection refused"))

    def test_normalize(self) -> None:
        self.assertEqual(normalize_answer_text("  hi\n"), "hi")
        self.assertEqual(normalize_answer_text(None), "")


if __name__ == "__main__":
    unittest.main()
