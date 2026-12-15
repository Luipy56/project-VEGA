"""Operator sequence: ambient buffer + wake/manual ask without requiring wake for buffer."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.buffer import ContextConfig, TemporalBuffer  # noqa: E402
from context.intent_route import ROUTE_LLM  # noqa: E402
from context.orchestrate import OrchestrationResult  # noqa: E402
from main import CommandService, load_config  # noqa: E402


def _orch_ok(text: str) -> OrchestrationResult:
    return OrchestrationResult(
        ok=True,
        text=text,
        reason="ok",
        iterations=1,
        status="complete",
        elapsed_ms=1.0,
        phases=("thinking",),
        prompt_version="pydantic_ai",
    )


class OperatorSequenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.buf = TemporalBuffer(ContextConfig(enabled=True, hard_gap_seconds=120.0))
        self.service = CommandService(load_config(ROOT / "config.toml"))
        self.client = MagicMock()
        self.service.attach_context(self.buf, ollama_client=self.client)

    def test_exact_phrases_feed_context_ask(self) -> None:
        self.buf.append("exact phrase alpha about the redmine outage", engine="apple")
        self.buf.append("exact phrase beta rollback checklist", engine="apple")
        handle = self.service.begin_request(execute_allowed=True)
        assert handle is not None
        decision = MagicMock(
            status="rejected",
            intent=None,
            model_score=0.1,
            confidence=0.1,
            reason="unknown",
            decide_ms=1.0,
            server_eval_ms=None,
            raw={},
        )

        def _orch(buffer, query, **kwargs):
            texts = [f.text for f in buffer.list()]
            self.assertTrue(any("alpha" in t for t in texts))
            self.assertTrue(any("beta" in t for t in texts))
            return _orch_ok("You mentioned alpha outage and beta rollback.")

        with patch.object(self.service.client, "decide", return_value=decision):
            with patch("main.dispatch") as dispatch_mock:
                with patch(
                    "context.pydantic_ai_backend.orchestrate_pydantic_ai_query",
                    side_effect=_orch,
                ) as orch_mock:
                    outcome = self.service.process_text(
                        "what was I saying",
                        handle,
                        execute_now=lambda: True,
                    )
        self.service.clear_active(handle)
        self.assertEqual(outcome.route, ROUTE_LLM)
        self.assertFalse(outcome.executed)
        dispatch_mock.assert_not_called()
        orch_mock.assert_called_once()
        self.client.chat_structured.assert_not_called()

    def test_manual_run_without_wake_routes(self) -> None:
        self.buf.append("manual ambient note about phase gates", engine="apple")
        handle = self.service.begin_request(execute_allowed=True)
        assert handle is not None
        decision = MagicMock(
            status="rejected",
            intent=None,
            model_score=0.1,
            confidence=0.1,
            reason="unknown",
            decide_ms=1.0,
            server_eval_ms=None,
            raw={},
        )

        def _orch(buffer, query, **kwargs):
            self.assertTrue(any("phase gates" in f.text for f in buffer.list()))
            return _orch_ok("Phase gates were in the ambient notes.")

        with patch.object(self.service.client, "decide", return_value=decision):
            with patch("main.dispatch") as dispatch_mock:
                with patch(
                    "context.pydantic_ai_backend.orchestrate_pydantic_ai_query",
                    side_effect=_orch,
                ) as orch_mock:
                    outcome = self.service.process_text(
                        "catch me up",
                        handle,
                        execute_now=lambda: True,
                    )
        self.service.clear_active(handle)
        self.assertEqual(outcome.route, ROUTE_LLM)
        self.assertFalse(outcome.executed)
        dispatch_mock.assert_not_called()
        orch_mock.assert_called_once()
        self.client.chat_structured.assert_not_called()


if __name__ == "__main__":
    unittest.main()
