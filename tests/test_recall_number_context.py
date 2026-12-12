"""Recall-number asks must attach historical context to Qwen."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from context import ContextConfig, TemporalBuffer
from context.llm_response import STATUS_COMPLETE, LlmResponse
from context.ollama_client import StructuredChatResult
from context.orchestrate import needs_historical_context, orchestrate_llm_query
from context.router import is_context_query


def _structured(status: str, answer: str | None) -> StructuredChatResult:
    resp = LlmResponse(status=status, answer=answer)
    return StructuredChatResult(
        ok=True,
        response=resp,
        reason="ok",
        text="",
        raw={"mock": True},
        elapsed_ms=1.0,
        parse=None,
    )


class RecallNumberContextTests(unittest.TestCase):
    def test_needs_history_for_number_recall(self) -> None:
        cases = [
            "qué número acababa de decir",
            "qué número dije",
            "what number did I just say",
            "cuál era el número",
            "recuérdame el número",
        ]
        for text in cases:
            with self.subTest(text=text):
                self.assertTrue(needs_historical_context(text), text)

    def test_context_allowlist_number_phrases(self) -> None:
        self.assertTrue(is_context_query("qué número dije"))
        self.assertTrue(is_context_query("what number did I just say"))

    def test_general_knowledge_still_skips_history(self) -> None:
        self.assertFalse(needs_historical_context("explica qué es un transformer"))
        self.assertFalse(needs_historical_context("quién eres"))

    def test_orchestrate_packs_number_from_buffer(self) -> None:
        clock = {"t": 1000.0}

        def _now() -> float:
            return clock["t"]

        buf = TemporalBuffer(
            ContextConfig(
                enabled=True,
                retention_seconds=1800.0,
                segment_gap_seconds=8.0,
                hard_gap_seconds=120.0,
                dedupe_seconds=1.5,
                max_fragments=50,
                max_chars=10_000,
            ),
            clock=_now,
        )
        clock["t"] += 1
        buf.append("VEGA, el número es 3030", engine="apple")
        clock["t"] += 2
        buf.append("otra cosa ambient", engine="apple")

        client = MagicMock()
        client.chat_structured.return_value = _structured(
            STATUS_COMPLETE, "Dijiste 3030."
        )
        routed = orchestrate_llm_query(
            buf,
            "qué número acababa de decir",
            client=client,
        )
        self.assertTrue(routed.ok)
        self.assertIn("3030", routed.prompt_context)
        user = client.chat_structured.call_args.args[0][0]["content"]
        self.assertIn("3030", user)
        self.assertIn("3030", routed.text)


if __name__ == "__main__":
    unittest.main()
