"""Offline tests for binary top-level intent routes + general Qwen path (FEAT 2501)."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.intent_route import (  # noqa: E402
    GENERAL_INTENT,
    ROUTE_LLM,
    ROUTE_LOCAL_TOOL,
    ROUTE_UNKNOWN,
    classify_top_level_route,
)
from context.llm_response import STATUS_COMPLETE, LlmResponse  # noqa: E402
from context.ollama_client import OllamaChatResult, StructuredChatResult  # noqa: E402
from context.orchestrate import ORCHESTRATION_SYSTEM_PROMPT  # noqa: E402
from context.router import (  # noqa: E402
    GENERAL_SYSTEM_PROMPT,
    answer_general_query,
    is_context_query,
)
from main import CommandService, load_config  # noqa: E402
from response_panel import SOURCE_QWEN, build_response_panel  # noqa: E402


def _ok_chat(text: str = "A transformer is a neural network architecture.") -> OllamaChatResult:
    return OllamaChatResult(
        ok=True, text=text, reason="ok", raw={"message": {"content": text}}, elapsed_ms=8.0
    )


def _ok_structured(
    text: str = "A transformer is a neural network architecture.",
) -> StructuredChatResult:
    return StructuredChatResult(
        ok=True,
        response=LlmResponse(status=STATUS_COMPLETE, answer=text),
        reason="ok",
        text=text,
        raw={"message": {"content": text}},
        elapsed_ms=8.0,
        parse=None,
    )


class _FakeDecision:
    def __init__(
        self,
        status: str,
        intent: str | None,
        model_score: float | None = 0.1,
        confidence: float | None = 0.1,
        reason: str = "unknown",
    ) -> None:
        self.status = status
        self.intent = intent
        self.model_score = model_score
        self.confidence = confidence
        self.reason = reason
        self.decide_ms = 4.0
        self.server_eval_ms = 1.0
        self.raw: dict[str, Any] | None = {"fake": True}


class ClassifyRouteTests(unittest.TestCase):
    def test_accepted_is_local_tool(self) -> None:
        got = classify_top_level_route(
            "open Chrome",
            laya_accepted=True,
            laya_intent="chrome_open",
            laya_score=0.91,
        )
        self.assertEqual(got.route, ROUTE_LOCAL_TOOL)
        self.assertAlmostEqual(got.confidence, 0.91)

    def test_acceptance_criteria_utterances(self) -> None:
        cases = [
            ("explain what a transformer is", ROUTE_LLM),
            ("VEGA, explain what a transformer is", ROUTE_LLM),
            ("what was I saying", ROUTE_LLM),
            ("VEGA, what was I saying?", ROUTE_LLM),
            ("don't open Chrome", ROUTE_LLM),
            ("VEGA, don't open Chrome", ROUTE_LLM),
            ("no abras Chrome", ROUTE_LLM),
            ("abre Firefox", ROUTE_LLM),
            ("continua con lo anterior", ROUTE_LLM),
        ]
        for text, expect in cases:
            with self.subTest(text=text):
                got = classify_top_level_route(text, laya_accepted=False)
                self.assertEqual(got.route, expect)

    def test_context_phrases_are_llm_not_subclass(self) -> None:
        self.assertTrue(is_context_query("I lost my train of thought"))
        self.assertTrue(is_context_query("se me fue el hilo"))
        self.assertTrue(is_context_query("catch me up"))
        got = classify_top_level_route("catch me up", laya_accepted=False)
        self.assertEqual(got.route, ROUTE_LLM)
        self.assertNotEqual(got.route, "llm_context")

    def test_soft_laya_miss_defaults_to_llm(self) -> None:
        got = classify_top_level_route(
            "tal vez mañana",
            laya_accepted=False,
            laya_reason="Classifier selected unknown",
        )
        self.assertEqual(got.route, ROUTE_LLM)
        self.assertIn("laya miss", got.reason.casefold())

    def test_percent_volume_goes_llm_no_tool(self) -> None:
        got = classify_top_level_route("volume to 12%", laya_accepted=False)
        self.assertEqual(got.route, ROUTE_LLM)

    def test_maestro_phrasing_defaults_to_llm(self) -> None:
        got = classify_top_level_route("ask Maestro to summarize", laya_accepted=False)
        self.assertEqual(got.route, ROUTE_LLM)

    def test_dataset_files_exist_and_size(self) -> None:
        path = ROOT / "tests" / "eval_laya_routes.jsonl"
        held = ROOT / "tests" / "eval_laya_routes_heldout.jsonl"
        self.assertTrue(path.is_file())
        self.assertTrue(held.is_file())
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
        held_rows = [
            json.loads(line) for line in held.read_text(encoding="utf-8").splitlines() if line
        ]
        self.assertGreaterEqual(len(rows), 100)
        self.assertGreaterEqual(len(held_rows), 20)
        self.assertTrue(all(r.get("split") == "heldout" for r in held_rows))
        labels = {r.get("expect_route") for r in rows + held_rows}
        self.assertTrue(labels <= {"local_tool", "llm", "unknown"})
        self.assertNotIn("llm_general", labels)
        self.assertNotIn("llm_context", labels)


class AnswerGeneralTests(unittest.TestCase):
    def test_general_chat_uses_system_prompt(self) -> None:
        client = MagicMock()
        client.chat.return_value = _ok_chat()
        got = answer_general_query("explain what a transformer is", client=client)
        self.assertTrue(got.ok)
        self.assertIn("transformer", got.text.casefold())
        kwargs = client.chat.call_args
        system = kwargs.kwargs.get("system") or kwargs[1].get("system")
        self.assertEqual(system, GENERAL_SYSTEM_PROMPT)
        self.assertIn("Never invent or execute tool calls", GENERAL_SYSTEM_PROMPT)

    def test_general_no_client(self) -> None:
        got = answer_general_query("what is an API", client=None)
        self.assertTrue(got.matched)
        self.assertFalse(got.ok)



def _fake_orch_result(text: str, *, prompt_version: str = "pydantic_ai"):
    from context.orchestrate import OrchestrationResult

    return OrchestrationResult(
        ok=True,
        text=text,
        reason="ok",
        matched=True,
        iterations=1,
        status="complete",
        prompt_context="",
        elapsed_ms=1.0,
        phases=("thinking",),
        prompt_version=prompt_version,
    )


class CommandServiceGeneralTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = CommandService(load_config(ROOT / "config.toml"))

    def test_general_path_when_laya_rejects(self) -> None:
        fake_ollama = MagicMock()
        self.service.attach_context(None, ollama_client=fake_ollama)
        handle = self.service.begin_request(execute_allowed=True)
        assert handle is not None
        decision = _FakeDecision(status="rejected", intent=None)
        with patch.object(self.service.client, "decide", return_value=decision):
            with patch("main.dispatch") as dispatch_mock:
                with patch(
                    "context.pydantic_ai_backend.orchestrate_pydantic_ai_query",
                    return_value=_fake_orch_result(
                        "A transformer is a neural sequence model."
                    ),
                ) as orch_mock:
                    outcome = self.service.process_text(
                        "explain what a transformer is",
                        handle,
                        execute_now=lambda: True,
                    )
        self.service.clear_active(handle)
        self.assertEqual(outcome.state, "Completed")
        self.assertEqual(outcome.intent, GENERAL_INTENT)
        self.assertEqual(outcome.route, ROUTE_LLM)
        self.assertFalse(outcome.executed)
        self.assertIn("transformer", outcome.result_text.casefold())
        self.assertEqual(outcome.orch_prompt_version, "pydantic_ai")
        dispatch_mock.assert_not_called()
        orch_mock.assert_called_once()
        fake_ollama.chat_structured.assert_not_called()

    def test_context_phrase_uses_orchestration(self) -> None:
        """Reminder phrasing routes llm → pydantic_ai orchestration (no tools)."""
        from context.buffer import ContextConfig, TemporalBuffer

        buf = TemporalBuffer(ContextConfig(enabled=True, hard_gap_seconds=120.0))
        buf.append("talking about transformers and attention", engine="apple")
        fake_ollama = MagicMock()
        self.service.attach_context(buf, ollama_client=fake_ollama)
        handle = self.service.begin_request(execute_allowed=True)
        assert handle is not None
        decision = _FakeDecision(status="rejected", intent=None)

        def _orch(buffer, query, **kwargs):
            # Prove ambient buffer reaches the current backend entrypoint.
            self.assertIs(buffer, buf)
            self.assertIn("saying", query.casefold())
            frags = buffer.list()
            self.assertTrue(any("transformers" in f.text for f in frags))
            return _fake_orch_result("You were talking about transformers.")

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
        self.assertEqual(outcome.state, "Completed")
        self.assertEqual(outcome.intent, GENERAL_INTENT)
        self.assertEqual(outcome.route, ROUTE_LLM)
        self.assertFalse(outcome.executed)
        self.assertIn("transformers", outcome.result_text.casefold())
        self.assertEqual(outcome.orch_prompt_version, "pydantic_ai")
        dispatch_mock.assert_not_called()
        orch_mock.assert_called_once()
        fake_ollama.chat_structured.assert_not_called()

    def test_negation_does_not_execute(self) -> None:
        """Negation must never dispatch tools; llm path may answer without tools."""
        fake_ollama = MagicMock()
        self.service.attach_context(None, ollama_client=fake_ollama)
        handle = self.service.begin_request(execute_allowed=True)
        assert handle is not None
        decision = _FakeDecision(
            status="rejected",
            intent="meta_or_negation",
            reason="meta_or_negation",
        )
        with patch.object(self.service.client, "decide", return_value=decision):
            with patch("main.dispatch") as dispatch_mock:
                with patch(
                    "context.pydantic_ai_backend.orchestrate_pydantic_ai_query",
                    return_value=_fake_orch_result(
                        "Understood — I will not open Chrome."
                    ),
                ) as orch_mock:
                    outcome = self.service.process_text(
                        "don't open Chrome",
                        handle,
                        execute_now=lambda: True,
                    )
        self.service.clear_active(handle)
        self.assertEqual(outcome.state, "Completed")
        self.assertEqual(outcome.route, ROUTE_LLM)
        self.assertFalse(outcome.executed)
        dispatch_mock.assert_not_called()
        orch_mock.assert_called_once()
        fake_ollama.chat_structured.assert_not_called()

    def test_tool_accept_sets_local_tool_route(self) -> None:
        handle = self.service.begin_request(execute_allowed=False)
        assert handle is not None
        decision = _FakeDecision(
            status="accepted",
            intent="chrome_open",
            model_score=0.88,
            confidence=0.88,
            reason="ok",
        )
        with patch.object(self.service.client, "decide", return_value=decision):
            outcome = self.service.process_text(
                "open Chrome", handle, execute_now=lambda: False
            )
        self.service.clear_active(handle)
        self.assertEqual(outcome.intent, "chrome_open")
        self.assertEqual(outcome.route, ROUTE_LOCAL_TOOL)
        self.assertEqual(outcome.state, "Preview")


class ResponsePanelGeneralTests(unittest.TestCase):
    def test_general_intent_is_qwen_panel(self) -> None:
        view = build_response_panel(
            state="Completed",
            intent=GENERAL_INTENT,
            result_text="A short explanation.",
        )
        self.assertEqual(view.source, SOURCE_QWEN)
        self.assertTrue(view.show_answer)
        self.assertIn("explanation", view.text.casefold())


if __name__ == "__main__":
    unittest.main()
