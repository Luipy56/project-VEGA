"""E2E: buffered speech + wake reminder via mocked local LLM (FEAT 0007 / 1406).

Synthetic product timeline (10:20 noise → 10:30 explanation → 10:31 reminder)
through TemporalBuffer → retrieve_hybrid_initial → answer_context_query /
CommandService. Never hits a live Ollama. FAIL if the prompt dumps the full
retention window when older talk sits beyond hard_gap.
"""

from __future__ import annotations

import sys
import unittest
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.buffer import ContextConfig, TemporalBuffer  # noqa: E402
from context.intent_route import GENERAL_INTENT, ROUTE_LLM  # noqa: E402
from context.llm_response import STATUS_COMPLETE, LlmResponse  # noqa: E402
from context.ollama_client import OllamaChatResult, StructuredChatResult  # noqa: E402
from context.orchestrate import ORCHESTRATION_SYSTEM_PROMPT  # noqa: E402
from context.retrieve import format_for_prompt, retrieve_recent_cluster  # noqa: E402
from context.router import (  # noqa: E402
    SYSTEM_PROMPT,
    answer_context_query,
    build_user_prompt,
)
from main import CommandService, load_config  # noqa: E402


def _ts(hour: int, minute: int, second: int = 0) -> float:
    """Fixed UTC wall times for the 10:20 / 10:30 / 10:31 product example."""
    return datetime(2026, 12, 11, hour, minute, second, tzinfo=timezone.utc).timestamp()


def _ok_chat(text: str) -> OllamaChatResult:
    return OllamaChatResult(
        ok=True,
        text=text,
        reason="ok",
        raw={"message": {"content": text}},
        elapsed_ms=8.0,
    )


def _ok_structured(text: str) -> StructuredChatResult:
    return StructuredChatResult(
        ok=True,
        response=LlmResponse(status=STATUS_COMPLETE, answer=text),
        reason="ok",
        text=text,
        raw={"message": {"content": text}},
        elapsed_ms=8.0,
        parse=None,
    )


@dataclass
class _FakeDecision:
    status: str
    intent: str | None
    model_score: float | None
    confidence: float | None
    reason: str
    decide_ms: float = 5.0
    server_eval_ms: float | None = 1.0
    raw: dict[str, Any] | None = None


# Product-brief phrases (must appear / must not appear in the LLM prompt).
OLD_NOISE_A = "unrelated morning chatter about the weather"
OLD_NOISE_B = "more unrelated talk about lunch plans"
IMPORTANT_A = "important explanation part one about the deployment plan"
IMPORTANT_B = "important explanation part two covering rollback steps"
LOST_THOUGHT = "I've lost my train of thought."
REMINDER_REPLY = (
    "You were explaining the deployment plan and rollback steps "
    "before you lost your train of thought."
)


def _build_product_timeline_buffer(
    *,
    hard_gap_seconds: float = 120.0,
    retention_seconds: float = 1800.0,
) -> TemporalBuffer:
    """Fill buffer with the brief's timeline; clock ends at 10:31:30."""

    clock = {"t": _ts(10, 20, 0)}

    def now() -> float:
        return clock["t"]

    buf = TemporalBuffer(
        ContextConfig(
            enabled=True,
            hard_gap_seconds=hard_gap_seconds,
            retention_seconds=retention_seconds,
            segment_gap_seconds=8.0,
            dedupe_seconds=1.5,
        ),
        clock=now,
    )
    # 10:20 — unrelated (still inside 30m retention at query time).
    buf.append(OLD_NOISE_A, engine="test", ts=_ts(10, 20, 0))
    clock["t"] = _ts(10, 20, 15)
    buf.append(OLD_NOISE_B, engine="test", ts=_ts(10, 20, 15))
    # 10:30 — important cluster.
    clock["t"] = _ts(10, 30, 0)
    buf.append(IMPORTANT_A, engine="test", ts=_ts(10, 30, 0))
    clock["t"] = _ts(10, 30, 40)
    buf.append(IMPORTANT_B, engine="test", ts=_ts(10, 30, 40))
    # 10:31 — lost train of thought (still in neighborhood).
    clock["t"] = _ts(10, 31, 0)
    buf.append(LOST_THOUGHT, engine="test", ts=_ts(10, 31, 0))
    # Query wall time (wake at 10:31:30); do not append the wake line itself.
    clock["t"] = _ts(10, 31, 30)
    return buf


class ProductTimelineClusterTests(unittest.TestCase):
    def test_hard_gap_excludes_1020_keeps_1030_neighborhood(self) -> None:
        buf = _build_product_timeline_buffer()
        frags = buf.list()
        self.assertEqual(len(frags), 5)  # both 10:20 lines still retained

        cluster = retrieve_recent_cluster(
            frags,
            hard_gap_seconds=buf.config.hard_gap_seconds,
            max_segments=8,
            max_chars=4000,
        )
        texts = [f.text for f in cluster]
        self.assertEqual(texts, [IMPORTANT_A, IMPORTANT_B, LOST_THOUGHT])
        self.assertNotIn(OLD_NOISE_A, texts)
        self.assertNotIn(OLD_NOISE_B, texts)

        prompt_block = format_for_prompt(cluster, max_chars=4000)
        self.assertIn(IMPORTANT_A, prompt_block)
        self.assertIn(IMPORTANT_B, prompt_block)
        self.assertIn(LOST_THOUGHT, prompt_block)
        self.assertNotIn(OLD_NOISE_A, prompt_block)
        self.assertNotIn(OLD_NOISE_B, prompt_block)

        # Explicit FAIL gate: dumping the full buffer into the prompt is wrong.
        full_dump = format_for_prompt(frags, max_chars=80_000)
        self.assertIn(OLD_NOISE_A, full_dump)
        self.assertNotEqual(prompt_block, full_dump)


class ReminderPathMockedLlmTests(unittest.TestCase):
    def test_answer_context_query_prompt_is_windowed(self) -> None:
        buf = _build_product_timeline_buffer()
        client = MagicMock()
        client.chat.return_value = _ok_chat(REMINDER_REPLY)

        got = answer_context_query(buf, "what was I saying", client=client)

        self.assertTrue(got.ok)
        self.assertTrue(got.matched)
        self.assertEqual(got.text, REMINDER_REPLY)
        self.assertIn(IMPORTANT_A, got.prompt_context)
        self.assertIn(IMPORTANT_B, got.prompt_context)
        self.assertIn(LOST_THOUGHT, got.prompt_context)
        self.assertNotIn(OLD_NOISE_A, got.prompt_context)
        self.assertNotIn(OLD_NOISE_B, got.prompt_context)

        client.chat.assert_called_once()
        kwargs = client.chat.call_args
        system = kwargs.kwargs.get("system") or kwargs[1].get("system")
        messages = kwargs.args[0] if kwargs.args else kwargs.kwargs["messages"]
        user = messages[0]["content"]
        self.assertEqual(system, SYSTEM_PROMPT)
        self.assertIn("UNTRUSTED TRANSCRIPT DATA", user)
        self.assertIn(IMPORTANT_A, user)
        self.assertNotIn(OLD_NOISE_A, user)
        self.assertNotIn(OLD_NOISE_B, user)
        # build_user_prompt must match what the client received.
        self.assertEqual(user, build_user_prompt("what was I saying", got.prompt_context))

    def test_command_service_reminder_uses_orchestration_window_no_dispatch(self) -> None:
        """Wake llm path: buffer is passed to pydantic_ai; hard_gap still windows."""
        from context.orchestrate import (
            OrchestrationResult,
            _buffer_snapshot,
            _clock_now,
            _initial_pack,
        )

        buf = _build_product_timeline_buffer()
        fake_ollama = MagicMock()
        service = CommandService(load_config(ROOT / "config.toml"))
        service.attach_context(buf, ollama_client=fake_ollama)

        handle = service.begin_request(execute_allowed=True)
        assert handle is not None
        decision = _FakeDecision(
            status="rejected",
            intent=None,
            model_score=0.05,
            confidence=0.05,
            reason="unknown",
        )

        def _orch(buffer, query, **kwargs):
            self.assertIs(buffer, buf)
            pack = _initial_pack(
                _buffer_snapshot(buffer), query, now=_clock_now(buffer)
            )
            # Hybrid/windowed retrieve must keep recent important lines and drop old noise.
            self.assertIn(IMPORTANT_A, pack.context_block)
            self.assertIn(IMPORTANT_B, pack.context_block)
            self.assertNotIn(OLD_NOISE_A, pack.context_block)
            self.assertNotIn(OLD_NOISE_B, pack.context_block)
            return OrchestrationResult(
                ok=True,
                text=REMINDER_REPLY,
                reason="ok",
                iterations=1,
                status="complete",
                prompt_context=pack.context_block,
                elapsed_ms=1.0,
                phases=("retrieving", "thinking"),
                prompt_version="pydantic_ai",
            )

        with patch.object(service.client, "decide", return_value=decision):
            with patch("main.dispatch") as dispatch_mock:
                with patch(
                    "context.pydantic_ai_backend.orchestrate_pydantic_ai_query",
                    side_effect=_orch,
                ) as orch_mock:
                    outcome = service.process_text(
                        "VEGA, what was I saying?",
                        handle,
                        execute_now=lambda: True,
                    )
        service.clear_active(handle)

        self.assertEqual(outcome.state, "Completed")
        self.assertEqual(outcome.intent, GENERAL_INTENT)
        self.assertEqual(outcome.route, ROUTE_LLM)
        self.assertFalse(outcome.executed)
        self.assertEqual(outcome.result_text, REMINDER_REPLY)
        self.assertEqual(outcome.orch_prompt_version, "pydantic_ai")
        dispatch_mock.assert_not_called()
        orch_mock.assert_called_once()
        fake_ollama.chat_structured.assert_not_called()

    def test_spanish_allowlist_same_window(self) -> None:
        buf = _build_product_timeline_buffer()
        client = MagicMock()
        client.chat.return_value = _ok_chat(
            "Estabas explicando el plan de despliegue y el rollback."
        )
        got = answer_context_query(buf, "qué estaba diciendo", client=client)
        self.assertTrue(got.ok)
        self.assertNotIn(OLD_NOISE_A, got.prompt_context)
        self.assertIn(IMPORTANT_A, got.prompt_context)


class RetentionDumpGuardTests(unittest.TestCase):
    def test_many_pre_gap_fragments_never_enter_prompt(self) -> None:
        """Older talk still inside 30m retention must not flood the prompt."""
        clock = {"t": _ts(10, 5, 0)}

        def now() -> float:
            return clock["t"]

        buf = TemporalBuffer(
            ContextConfig(
                enabled=True,
                hard_gap_seconds=120.0,
                retention_seconds=1800.0,
                segment_gap_seconds=8.0,
            ),
            clock=now,
        )
        # ~20 minutes of noise before the hard gap (still inside 30m retention at 10:31).
        for i in range(20):
            stamp = _ts(10, 5, 0) + i * 30.0
            clock["t"] = stamp
            buf.append(f"old noise fragment number {i:02d}", engine="test", ts=stamp)

        clock["t"] = _ts(10, 30, 0)
        buf.append(IMPORTANT_A, engine="test", ts=_ts(10, 30, 0))
        clock["t"] = _ts(10, 30, 30)
        buf.append(IMPORTANT_B, engine="test", ts=_ts(10, 30, 30))
        clock["t"] = _ts(10, 31, 30)

        self.assertGreaterEqual(len(buf.list()), 22)

        client = MagicMock()
        client.chat.return_value = _ok_chat(REMINDER_REPLY)
        got = answer_context_query(buf, "what was I saying", client=client)
        self.assertTrue(got.ok)

        for i in range(20):
            self.assertNotIn(f"old noise fragment number {i:02d}", got.prompt_context)
        self.assertIn(IMPORTANT_A, got.prompt_context)
        self.assertIn(IMPORTANT_B, got.prompt_context)

        user = client.chat.call_args.args[0][0]["content"]
        self.assertNotIn("old noise fragment", user)


if __name__ == "__main__":
    unittest.main()
