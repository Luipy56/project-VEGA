"""Operator sequence: ambient typed lines then Vega context ask."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock

from context.buffer import ContextConfig, TemporalBuffer
from context.ollama_client import OllamaClient, OllamaConfig
from context.router import CONTEXT_INTENT, is_context_query
from listen.wake import extract_command
from main import CommandService, load_config

ROOT = Path(__file__).resolve().parents[1]


def _submit_like(service, buf, text: str) -> dict:
    """Mirror ui.submit buffer-on-no-wake + wake process_text."""
    wake = extract_command(text)
    if not wake.activated or not wake.command:
        if wake.reason == "no_wake" and buf.config.enabled:
            buf.append(text, engine="typed")
            return {"state": "Completed", "intent": "buffered", "buf": [f.text for f in buf.list()]}
        return {"state": "Rejected", "intent": None, "buf": [f.text for f in buf.list()]}
    command = wake.command
    handle = service.begin_request(execute_allowed=False)
    assert handle is not None
    outcome = service.process_text(command, handle, execute_now=lambda: False)
    service.clear_active(handle)
    if not is_context_query(command) and getattr(outcome, "intent", None) != CONTEXT_INTENT:
        service.note_user_utterance(command, engine="typed")
    return {
        "state": outcome.state,
        "intent": outcome.intent,
        "result": outcome.result_text or "",
        "buf": [f.text for f in buf.list()],
    }


class OperatorSequenceTests(unittest.TestCase):
    def test_exact_phrases_feed_context_ask(self) -> None:
        cfg = load_config(ROOT / "config.toml")
        raw = dict(cfg.raw.get("context") or {})
        raw["enabled"] = True
        buf = TemporalBuffer(ContextConfig.from_mapping(raw))
        client = MagicMock()
        client.chat.return_value = MagicMock(
            ok=True,
            text="Hablabas de leer algo y decir 3030, luego Buah, Sí, No sé y Uy.",
            reason="ok",
            elapsed_ms=10.0,
            raw={},
        )
        service = CommandService(cfg)
        service.attach_context(buf, ollama_client=client)

        phrases = [
            "Si lees esto, di 3030",
            "Buah",
            "Sí",
            "No sé",
            "Uy...",
            "Vega, de qué estabamos hablando?",
        ]
        last = None
        for p in phrases:
            last = _submit_like(service, buf, p)
        assert last is not None
        self.assertEqual(last["state"], "Completed")
        self.assertEqual(last["intent"], CONTEXT_INTENT)
        self.assertIn("3030", " ".join(last["buf"]))
        self.assertIn("Buah", " ".join(last["buf"]))
        self.assertTrue(client.chat.called)
        # prompt must include buffered ambient text
        args, kwargs = client.chat.call_args
        user = args[0][0]["content"] if args else ""
        self.assertIn("3030", user)
        self.assertIn("Buah", user)


if __name__ == "__main__":
    unittest.main()
