"""Unit tests for bounded LLM orchestration (FEAT 2504)."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]

from context.buffer import ContextConfig, TemporalBuffer  # noqa: E402
from context.llm_response import (  # noqa: E402
    STATUS_COMPLETE,
    STATUS_INSUFFICIENT_CONTEXT,
    STATUS_NEED_MORE_CONTEXT,
    LlmResponse,
)
from context.ollama_client import StructuredChatResult  # noqa: E402
from context.orchestrate import (  # noqa: E402
    FINAL_ITERATION_INSTRUCTION,
    MAX_LLM_ITERATIONS,
    SAFE_FALLBACK_ANSWER,
    build_orchestration_user_prompt,
    orchestrate_llm_query,
)
from context.retrieve import retrieve_expand, retrieve_hybrid_initial  # noqa: E402
from main import CommandService, load_config  # noqa: E402


def _structured(
    status: str,
    answer: str | None,
    *,
    ok: bool = True,
    reason: str = "ok",
    elapsed_ms: float = 12.0,
) -> StructuredChatResult:
    resp = LlmResponse(status=status, answer=answer) if ok else None  # type: ignore[arg-type]
    return StructuredChatResult(
        ok=ok,
        response=resp,
        reason=reason,
        text="",
        raw={"mock": True},
        elapsed_ms=elapsed_ms,
        parse=None,
    )


class RetrieveExpandTests(unittest.TestCase):
    def test_expand_grows_toward_max_chars(self) -> None:
        frags = []
        buf = TemporalBuffer(ContextConfig(enabled=True, hard_gap_seconds=120.0))
        # Build via buffer so fragments share real timestamps.
        clock = {"t": 1000.0}

        def now() -> float:
            return clock["t"]

        buf = TemporalBuffer(
            ContextConfig(enabled=True, hard_gap_seconds=120.0), clock=now
        )
        for i in range(10):
            clock["t"] = 1000.0 + i
            buf.append(("x" * 400) + f"-{i}", engine="test", ts=clock["t"])
        frags = buf.list()
        initial = retrieve_hybrid_initial(
            frags,
            hard_gap_seconds=120.0,
            min_fragments=2,
            target_chars=800,
            max_chars=5600,
        )
        self.assertLess(sum(len(f.text) for f in initial), 5600)
        expanded = retrieve_expand(
            frags,
            initial,
            hard_gap_seconds=120.0,
            max_chars=5600,
        )
        self.assertGreaterEqual(len(expanded), len(initial))
        self.assertGreaterEqual(
            sum(len(f.text) for f in expanded),
            sum(len(f.text) for f in initial),
        )


class OrchestrationPromptTests(unittest.TestCase):
    def test_final_iteration_injects_trusted_instruction(self) -> None:
        prompt = build_orchestration_user_prompt(
            "what was I saying",
            "hello world",
            final_iteration=True,
        )
        self.assertIn(FINAL_ITERATION_INSTRUCTION, prompt)
        self.assertIn("UNTRUSTED TRANSCRIPT DATA", prompt)
        self.assertIn("hello world", prompt)

    def test_empty_context_does_not_invent_history(self) -> None:
        prompt = build_orchestration_user_prompt("explain gravity", "")
        self.assertIn("No transcript fragments available", prompt)
        self.assertNotIn("BEGIN UNTRUSTED", prompt)


class OrchestrationLoopTests(unittest.TestCase):
    def test_complete_stops_after_one_call(self) -> None:
        client = MagicMock()
        client.chat_structured.return_value = _structured(
            STATUS_COMPLETE, "A transformer is an architecture."
        )
        got = orchestrate_llm_query(None, "explain transformers", client=client)
        self.assertTrue(got.ok)
        self.assertEqual(got.iterations, 1)
        self.assertEqual(got.status, STATUS_COMPLETE)
        self.assertIn("transformer", got.text.casefold())
        self.assertEqual(client.chat_structured.call_count, 1)

    def test_max_three_calls_when_always_need_more(self) -> None:
        client = MagicMock()
        client.chat_structured.return_value = _structured(
            STATUS_NEED_MORE_CONTEXT, None
        )
        clock = {"t": 50.0}

        def now() -> float:
            return clock["t"]

        buf = TemporalBuffer(
            ContextConfig(
                enabled=True,
                hard_gap_seconds=120.0,
                min_fragments=2,
                target_context_chars=200,
                max_initial_context_chars=2000,
            ),
            clock=now,
        )
        for i in range(8):
            clock["t"] = 50.0 + i
            buf.append(f"topic fragment number {i} " + ("y" * 80), engine="t")

        got = orchestrate_llm_query(buf, "what was I saying", client=client)
        self.assertEqual(client.chat_structured.call_count, MAX_LLM_ITERATIONS)
        self.assertEqual(got.iterations, MAX_LLM_ITERATIONS)
        self.assertLessEqual(got.iterations, 3)
        self.assertTrue(got.ok)
        self.assertEqual(got.text, SAFE_FALLBACK_ANSWER)
        # Final call must include FINAL ITERATION instruction.
        last_call = client.chat_structured.call_args_list[-1]
        user = last_call.args[0][0]["content"]
        self.assertIn(FINAL_ITERATION_INSTRUCTION, user)

    def test_need_more_then_complete_is_two_calls(self) -> None:
        client = MagicMock()
        client.chat_structured.side_effect = [
            _structured(STATUS_NEED_MORE_CONTEXT, None),
            _structured(STATUS_COMPLETE, "You were talking about deploy."),
        ]
        clock = {"t": 10.0}

        def now() -> float:
            return clock["t"]

        buf = TemporalBuffer(ContextConfig(enabled=True), clock=now)
        buf.append("deploy the router tonight", engine="t", ts=10.0)
        got = orchestrate_llm_query(buf, "what was I saying", client=client)
        self.assertTrue(got.ok)
        self.assertEqual(got.iterations, 2)
        self.assertEqual(got.status, STATUS_COMPLETE)
        self.assertIn("deploy", got.text.casefold())

    def test_insufficient_context_ok_with_answer(self) -> None:
        client = MagicMock()
        client.chat_structured.return_value = _structured(
            STATUS_INSUFFICIENT_CONTEXT,
            "No recent speech available.",
        )
        got = orchestrate_llm_query(None, "what was I saying", client=client)
        self.assertTrue(got.ok)
        self.assertEqual(got.iterations, 1)
        self.assertEqual(got.status, STATUS_INSUFFICIENT_CONTEXT)
        self.assertIn("No recent speech", got.text)

    def test_disabled_buffer_has_no_transcript_in_prompt(self) -> None:
        client = MagicMock()
        client.chat_structured.return_value = _structured(
            STATUS_COMPLETE, "Gravity pulls masses together."
        )
        buf = TemporalBuffer(ContextConfig(enabled=False))
        buf.append("secret leftover", engine="t")  # ignored while disabled
        got = orchestrate_llm_query(buf, "explain gravity", client=client)
        self.assertTrue(got.ok)
        user = client.chat_structured.call_args.args[0][0]["content"]
        self.assertNotIn("secret leftover", user)
        self.assertIn("No transcript fragments available", user)

    def test_empty_enabled_buffer_no_invented_history(self) -> None:
        client = MagicMock()
        client.chat_structured.return_value = _structured(
            STATUS_INSUFFICIENT_CONTEXT,
            "Nothing in the buffer yet.",
        )
        buf = TemporalBuffer(ContextConfig(enabled=True))
        got = orchestrate_llm_query(buf, "what was I saying", client=client)
        self.assertTrue(got.ok)
        user = client.chat_structured.call_args.args[0][0]["content"]
        self.assertIn("No transcript fragments available", user)

    def test_no_client(self) -> None:
        got = orchestrate_llm_query(None, "hello", client=None)
        self.assertFalse(got.ok)
        self.assertIn("not configured", got.reason.casefold())

    def test_never_calls_tools_via_side_effects(self) -> None:
        client = MagicMock()
        client.chat_structured.return_value = _structured(
            STATUS_COMPLETE, "ok"
        )
        with patch("tools.dispatch") as dispatch_mock:
            orchestrate_llm_query(None, "open Chrome", client=client)
        dispatch_mock.assert_not_called()
        client.chat.assert_not_called()

    def test_hard_cap_cannot_exceed_three_even_if_arg_higher(self) -> None:
        client = MagicMock()
        client.chat_structured.return_value = _structured(
            STATUS_NEED_MORE_CONTEXT, None
        )
        got = orchestrate_llm_query(
            None, "more please", client=client, max_iterations=99
        )
        self.assertEqual(got.iterations, 3)
        self.assertEqual(client.chat_structured.call_count, 3)


class CommandServiceOrchestrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = CommandService(load_config(ROOT / "config.toml"))

    def test_llm_route_uses_chat_structured_not_free_chat(self) -> None:
        fake = MagicMock()
        fake.chat_structured.return_value = _structured(
            STATUS_COMPLETE, "A transformer is a neural net block."
        )
        self.service.attach_context(None, ollama_client=fake)
        handle = self.service.begin_request(execute_allowed=True)
        assert handle is not None

        class _Dec:
            status = "rejected"
            intent = None
            model_score = 0.1
            confidence = 0.1
            reason = "unknown"
            decide_ms = 1.0
            server_eval_ms = None
            raw = {}

        with patch.object(self.service.client, "decide", return_value=_Dec()):
            with patch("main.dispatch") as dispatch_mock:
                outcome = self.service.process_text(
                    "explain what a transformer is",
                    handle,
                    execute_now=lambda: True,
                )
        self.service.clear_active(handle)
        self.assertEqual(outcome.state, "Completed")
        self.assertIn("transformer", outcome.result_text.casefold())
        fake.chat_structured.assert_called_once()
        fake.chat.assert_not_called()
        dispatch_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
