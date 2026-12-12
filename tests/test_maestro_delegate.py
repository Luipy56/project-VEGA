"""delegate_to_maestro orchestrator path (stub transport honesty)."""

from __future__ import annotations

import unittest
from typing import Any

from context.buffer import TemporalBuffer
from context.llm_response import LlmResponse, MaestroRequest, STATUS_DELEGATE_TO_MAESTRO
from context.ollama_client import StructuredChatResult
from context.orchestrate import orchestrate_llm_query


class _FakeClient:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.calls = 0

    def chat_structured(self, messages, *, system=None):  # noqa: ANN001
        self.calls += 1
        from context.llm_response import validate_llm_response_obj

        parsed = validate_llm_response_obj(self.payload)
        return StructuredChatResult(
            ok=parsed.ok,
            response=parsed.response,
            reason=parsed.reason,
            text="",
            elapsed_ms=1.0,
            raw={"fake": True},
        )


class MaestroDelegateTests(unittest.TestCase):
    def test_stub_transport_truthful_message(self) -> None:
        client = _FakeClient(
            {
                "status": "delegate_to_maestro",
                "answer": None,
                "maestro_request": {
                    "kind": "query",
                    "prompt": "¿qué está haciendo Maestro ahora?",
                },
            }
        )
        buf = TemporalBuffer()
        got = orchestrate_llm_query(
            buf,
            "¿qué está haciendo Maestro ahora?",
            client=client,  # type: ignore[arg-type]
            prompt_config={"vema": {"enabled": True, "transport": "stub"}},
        )
        self.assertTrue(got.ok)
        self.assertEqual(got.status, STATUS_DELEGATE_TO_MAESTRO)
        self.assertIn("transport", got.text.casefold())
        self.assertNotIn("discord", got.text.casefold())
        self.assertEqual(client.calls, 1)


if __name__ == "__main__":
    unittest.main()
