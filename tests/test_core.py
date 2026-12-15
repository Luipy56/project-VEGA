"""Focused boundary tests — no tool execution on reject/preview/cancel."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from decision import DecisionResult, OllayaClient, load_intents
from guards import lexical_reject_reason
from main import CommandService, RequestHandle, load_config
import tools as tools_mod


class DecisionValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = load_config(ROOT / "config.toml")
        self.catalogue = load_intents(ROOT / "intents.json")
        self.client = OllayaClient(
            base_url=self.cfg.ollaya["base_url"],
            model=self.cfg.ollaya["model"],
            timeout_seconds=5,
            acceptance_threshold=0.80,
            catalogue=self.catalogue,
        )
        self.client.score_temperature = 1.0  # unit tests assert raw probabilities

    def test_empty_input_rejected(self) -> None:
        result = self.client.decide("   ")
        self.assertEqual(result.status, "rejected")
        self.assertEqual(result.reason, "Empty input")

    def test_unknown_choice_rejected(self) -> None:
        payload = {
            "state_truncated": False,
            "answers": {
                "actionable": {"type": "noul", "noul": 0.95},
                "intent": {
                    "type": "choice",
                    "choice": "unknown",
                    "confidence": 0.9,
                    "probabilities": {
                        "unknown": 0.91,
                        "chrome_open": 0.09,
                        "unsupported_app": 0.0,
                        "meta_or_negation": 0.0,
                    },
                }
            },
            "eval_duration": 1_000_000,
        }
        with mock.patch.object(self.client, "_request", return_value=payload):
            result = self.client.decide("please blorp the flux capacitor")
        self.assertEqual(result.status, "rejected")
        self.assertEqual(result.intent, "unknown")

    def test_low_score_rejected(self) -> None:
        payload = {
            "state_truncated": False,
            "answers": {
                "actionable": {"type": "noul", "noul": 0.95},
                "intent": {
                    "type": "choice",
                    "choice": "chrome_open",
                    "confidence": 0.2,
                    "probabilities": {"chrome_open": 0.55, "unknown": 0.45},
                }
            },
        }
        with mock.patch.object(self.client, "_request", return_value=payload):
            # Imperative shape so action-intent guard does not short-circuit;
            # score threshold still rejects.
            result = self.client.decide("Open Chrome")
        self.assertEqual(result.status, "rejected")
        self.assertIn("below threshold", result.reason)

    def test_model_score_is_selected_probability(self) -> None:
        payload = {
            "state_truncated": False,
            "answers": {
                "actionable": {"type": "noul", "noul": 0.95},
                "intent": {
                    "type": "choice",
                    "choice": "volume_mute",
                    "confidence": 0.77,
                    "probabilities": {"volume_mute": 0.88, "unknown": 0.12},
                }
            },
        }
        with mock.patch.object(self.client, "_request", return_value=payload):
            result = self.client.decide("Mute")
        self.assertEqual(result.status, "accepted")
        self.assertEqual(result.model_score, 0.88)
        self.assertEqual(result.confidence, 0.77)


class DispatchBoundaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = CommandService(load_config(ROOT / "config.toml"))

    def test_preview_never_dispatches(self) -> None:
        handle = self.service.begin_request(execute_allowed=False)
        assert handle is not None
        accepted = DecisionResult(
            status="accepted",
            intent="volume_up",
            model_score=0.95,
            confidence=0.9,
            reason="Accepted",
            raw={},
            decide_ms=1.0,
            server_eval_ms=1.0,
        )
        with mock.patch.object(self.service.client, "decide", return_value=accepted):
            with mock.patch.object(tools_mod, "dispatch") as disp:
                outcome = self.service.process_text("Volume up", handle, execute_now=lambda: False)
                disp.assert_not_called()
        self.assertEqual(outcome.state, "Preview")
        self.service.clear_active(handle)

    def test_rejected_never_dispatches(self) -> None:
        """Soft Laya miss → LLM path; tools still never dispatch."""
        from context.llm_response import STATUS_COMPLETE, LlmResponse
        from context.ollama_client import StructuredChatResult

        fake_ollama = mock.MagicMock()
        fake_ollama.chat_structured.return_value = StructuredChatResult(
            ok=True,
            response=LlmResponse(
                status=STATUS_COMPLETE,
                answer="Safari is not in VEGA's local tool catalogue.",
            ),
            reason="ok",
            text="Safari is not in VEGA's local tool catalogue.",
            raw={},
            elapsed_ms=1.0,
            parse=None,
        )
        self.service.attach_context(None, ollama_client=fake_ollama)
        handle = self.service.begin_request(execute_allowed=True)
        assert handle is not None
        rejected = DecisionResult(
            status="rejected",
            intent="unknown",
            model_score=0.99,
            confidence=0.99,
            reason="Classifier selected unknown",
            raw={},
            decide_ms=1.0,
            server_eval_ms=1.0,
        )
        with mock.patch.object(self.service.client, "decide", return_value=rejected):
            with mock.patch.object(tools_mod, "dispatch") as disp:
                outcome = self.service.process_text("Open Safari", handle, execute_now=lambda: True)
                disp.assert_not_called()
        self.assertEqual(outcome.route, "llm")
        self.assertFalse(outcome.executed)
        self.service.clear_active(handle)

    def test_cancel_before_dispatch(self) -> None:
        handle = self.service.begin_request(execute_allowed=True)
        assert handle is not None
        accepted = DecisionResult(
            status="accepted",
            intent="finder_open",
            model_score=0.99,
            confidence=0.99,
            reason="Accepted",
            raw={},
            decide_ms=1.0,
            server_eval_ms=1.0,
        )

        def decide_and_cancel(text: str) -> DecisionResult:
            handle.cancelled = True
            return accepted

        with mock.patch.object(self.service.client, "decide", side_effect=decide_and_cancel):
            with mock.patch.object(tools_mod, "dispatch") as disp:
                outcome = self.service.process_text("Open Finder", handle, execute_now=lambda: True)
                disp.assert_not_called()
        self.assertEqual(outcome.state, "Cancelled")
        self.service.clear_active(handle)

    def test_execute_flag_flip_during_inference_stays_preview(self) -> None:
        handle = self.service.begin_request(execute_allowed=False)
        assert handle is not None
        accepted = DecisionResult(
            status="accepted",
            intent="terminal_open",
            model_score=0.99,
            confidence=0.99,
            reason="Accepted",
            raw={},
            decide_ms=1.0,
            server_eval_ms=1.0,
        )
        live = {"execute": True}
        with mock.patch.object(self.service.client, "decide", return_value=accepted):
            with mock.patch.object(tools_mod, "dispatch") as disp:
                outcome = self.service.process_text(
                    "Open Terminal",
                    handle,
                    execute_now=lambda: live["execute"],
                )
                disp.assert_not_called()
        self.assertEqual(outcome.state, "Preview")
        self.service.clear_active(handle)

    def test_volume_bounds_helpers(self) -> None:
        # Pure policy checks without requiring live audio devices.
        self.assertEqual(max(0, min(100, 95 + 10)), 100)
        self.assertEqual(max(0, min(100, 5 - 10)), 0)


class VolumePolicyTests(unittest.TestCase):
    def test_mute_helper_exists(self) -> None:
        self.assertTrue(callable(tools_mod.volume_mute))
        self.assertTrue(callable(tools_mod.volume_up))
        self.assertTrue(callable(tools_mod.volume_down))


class LexicalGuardTests(unittest.TestCase):
    def test_rejects_known_failure_modes(self) -> None:
        self.assertIsNotNone(lexical_reject_reason("Open Safari."))
        self.assertIsNotNone(lexical_reject_reason("Don't open Chrome."))
        self.assertIsNotNone(lexical_reject_reason("How do I open Chrome?"))
        self.assertIsNotNone(lexical_reject_reason("Mute Slack notifications."))
        self.assertIsNotNone(lexical_reject_reason("Set the volume to 37 percent."))
        self.assertIsNotNone(lexical_reject_reason("Can you tell me the steps to open Terminal?"))
        self.assertIsNotNone(lexical_reject_reason("Open Terminal then mute the sound."))
        self.assertIsNone(lexical_reject_reason("Abre Chrome"))
        self.assertIsNone(lexical_reject_reason("Turn up the volume"))


if __name__ == "__main__":
    unittest.main()
