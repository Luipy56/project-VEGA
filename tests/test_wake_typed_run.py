"""Typed Run must require VEGA wake; buffer notes feed llm_context."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from context.buffer import ContextConfig, TemporalBuffer
from context.intent_route import ROUTE_LLM_GENERAL, classify_top_level_route
from context.router import is_context_query
from listen.wake import extract_command
from main import CommandService, load_config
from response_panel import build_response_panel
from context.router import CONTEXT_INTENT

ROOT = Path(__file__).resolve().parents[1]


class WakeTypedTests(unittest.TestCase):
    def test_hola_without_wake_inactive(self) -> None:
        self.assertFalse(extract_command("Hola").activated)

    def test_vega_hola_strips(self) -> None:
        d = extract_command("VEGA, Hola")
        self.assertTrue(d.activated)
        self.assertEqual(d.command.casefold(), "hola")

    def test_estabamos_is_context(self) -> None:
        self.assertTrue(is_context_query("VEGA, de qué estábamos hablando?"))
        # after wake strip
        self.assertTrue(is_context_query("de qué estábamos hablando?"))

    def test_reply_probe_routes_general(self) -> None:
        top = classify_top_level_route(
            "si lees esto di 3030",
            laya_accepted=False,
            laya_reason="unknown",
        )
        self.assertEqual(top.route, ROUTE_LLM_GENERAL)

    def test_empty_buffer_panel_not_qwen_failed(self) -> None:
        view = build_response_panel(
            state="Rejected",
            intent=CONTEXT_INTENT,
            result_text=(
                "No recent speech in the context buffer. With Temporal Context on, "
                "run VEGA commands (typed or Always Listening) first, then ask again."
            ),
        )
        self.assertEqual(view.label, "System")
        self.assertNotEqual(view.phase, "failed")


class BufferNoteTests(unittest.TestCase):
    def test_note_user_utterance_records(self) -> None:
        service = CommandService(load_config(ROOT / "config.toml"))
        buf = TemporalBuffer(ContextConfig(enabled=True, retention_seconds=600))
        service.attach_context(buf)
        service.note_user_utterance("si lees esto di 3030", engine="typed")
        service.note_user_utterance("hola", engine="typed")
        texts = [f.text.casefold() for f in buf.list()]
        self.assertIn("si lees esto di 3030", texts)
        self.assertIn("hola", texts)


if __name__ == "__main__":
    unittest.main()
