"""Operator sequence: ambient buffer fill then Manual Run context ask.

Ambient lines are captured without routing (Always Listening / direct append).
Manual Run does **not** require a wake word (LLM-first FEAT 1302).
"""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock

from context.buffer import ContextConfig, TemporalBuffer
from context.intent_route import GENERAL_INTENT
from context.llm_response import STATUS_COMPLETE, LlmResponse
from context.ollama_client import StructuredChatResult
from context.router import is_context_query
from listen.wake import extract_command
from main import CommandService, load_config

ROOT = Path(__file__).resolve().parents[1]


def _manual_run(service, text: str) -> dict:
    """Mirror ui.submit Manual Run: optional wake strip, then process_text."""
    wake = extract_command(text)
    if wake.reason in {"wake_only", "too_short", "empty"}:
        return {"state": "Rejected", "intent": None, "result": wake.reason}
    command = wake.command if wake.activated and wake.command else text
    handle = service.begin_request(execute_allowed=False)
    assert handle is not None
    outcome = service.process_text(command, handle, execute_now=lambda: False)
    service.clear_active(handle)
    if not is_context_query(command) and getattr(outcome, "intent", None) != GENERAL_INTENT:
        service.note_user_utterance(command, engine="typed")
    return {
        "state": outcome.state,
        "intent": outcome.intent,
        "result": outcome.result_text or "",
    }


class OperatorSequenceTests(unittest.TestCase):
    def test_exact_phrases_feed_context_ask(self) -> None:
        cfg = load_config(ROOT / "config.toml")
        raw = dict(cfg.raw.get("context") or {})
        raw["enabled"] = True
        buf = TemporalBuffer(ContextConfig.from_mapping(raw))
        client = MagicMock()
        client.chat_structured.return_value = StructuredChatResult(
            ok=True,
            response=LlmResponse(
                status=STATUS_COMPLETE,
                answer="Hablabas de leer algo y decir 3030, luego Buah, Sí, No sé y Uy.",
            ),
            reason="ok",
            text="Hablabas de leer algo y decir 3030, luego Buah, Sí, No sé y Uy.",
            raw={},
            elapsed_ms=10.0,
            parse=None,
        )
        service = CommandService(cfg)
        service.attach_context(buf, ollama_client=client)

        # Ambient capture (no routing) — Always Listening without wake.
        for p in ("Si lees esto, di 3030", "Buah", "Sí", "No sé", "Uy..."):
            buf.append(p, engine="typed")

        # Manual Run: wake optional.
        last = _manual_run(service, "de qué estabamos hablando?")
        self.assertEqual(last["state"], "Completed")
        self.assertEqual(last["intent"], GENERAL_INTENT)
        self.assertIn("3030", " ".join(f.text for f in buf.list()))
        self.assertIn("Buah", " ".join(f.text for f in buf.list()))
        self.assertTrue(client.chat_structured.called)
        args, kwargs = client.chat_structured.call_args
        user = ""
        if args:
            user = args[0][0]["content"] if args[0] else ""
        if not user and kwargs:
            msgs = kwargs.get("messages") or []
            user = msgs[0]["content"] if msgs else ""
        if not user and kwargs:
            user = str(kwargs.get("user") or kwargs.get("prompt") or "")
        self.assertIn("3030", user)
        self.assertIn("Buah", user)

    def test_manual_run_without_wake_routes(self) -> None:
        cfg = load_config(ROOT / "config.toml")
        service = CommandService(cfg)
        client = MagicMock()
        client.chat_structured.return_value = StructuredChatResult(
            ok=True,
            response=LlmResponse(status=STATUS_COMPLETE, answer="A short hello."),
            reason="ok",
            text="A short hello.",
            raw={},
            elapsed_ms=5.0,
            parse=None,
        )
        service.attach_context(None, ollama_client=client)
        got = _manual_run(service, "hello there")
        self.assertEqual(got["state"], "Completed")
        self.assertEqual(got["intent"], GENERAL_INTENT)
        self.assertTrue(client.chat_structured.called)


if __name__ == "__main__":
    unittest.main()
