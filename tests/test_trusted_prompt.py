"""Unit tests for split trusted system prompts (FEAT 2508)."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]

from context.llm_response import STATUS_COMPLETE, LlmResponse  # noqa: E402
from context.ollama_client import StructuredChatResult  # noqa: E402
from context.orchestrate import (  # noqa: E402
    ORCHESTRATION_SYSTEM_PROMPT_VERSION,
    clear_orchestration_conversation,
    orchestrate_llm_query,
)
from context.trusted_prompt import (  # noqa: E402
    TRUSTED_SYSTEM_PROMPT_VERSION,
    clear_trusted_prompt_cache,
    load_trusted_system_prompt,
)
from main import CommandService, load_config  # noqa: E402
from response_panel import build_orch_diagnostics  # noqa: E402


def _structured(answer: str) -> StructuredChatResult:
    return StructuredChatResult(
        ok=True,
        response=LlmResponse(status=STATUS_COMPLETE, answer=answer),
        reason="ok",
        text="",
        raw={"mock": True},
        elapsed_ms=5.0,
        parse=None,
    )


class TrustedPromptAssemblyTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_trusted_prompt_cache()

    def tearDown(self) -> None:
        clear_trusted_prompt_cache()

    def test_version_and_parts_present(self) -> None:
        prompt = load_trusted_system_prompt(None)
        self.assertEqual(prompt.version, "v3")
        self.assertEqual(TRUSTED_SYSTEM_PROMPT_VERSION, "v3")
        self.assertEqual(ORCHESTRATION_SYSTEM_PROMPT_VERSION, "v3")
        body = prompt.text
        self.assertIn("VEGA_TRUSTED_SYSTEM_PROMPT v3", body)
        self.assertIn("VEGA identity", body)
        self.assertIn("VEGA behavior", body)
        self.assertIn("VEGA orchestration contract", body)
        self.assertIn("need_more_context", body)
        self.assertIn("CURRENT_REQUEST", body)
        self.assertIn("HISTORICAL_CONTEXT", body)
        self.assertNotIn("already_sent_to_llm", body)

    def test_speaks_as_vega_not_qwen_by_default(self) -> None:
        body = load_trusted_system_prompt(None).text.casefold()
        self.assertIn("you are **vega**", body)
        self.assertIn("speak and answer as vega", body)
        self.assertIn("introduce yourself as the model", body)
        self.assertIn("do **not** introduce yourself as the model", body)
        # Model may appear in capability facts; identity forbids default self-ID as Qwen.
        self.assertIn("only name the model when the user asks", body)

    def test_injects_configured_model_tag(self) -> None:
        prompt = load_trusted_system_prompt(
            {
                "context": {"ollama_model": "custom-tag:7b", "enabled": True},
                "vema": {"enabled": False},
            }
        )
        self.assertEqual(prompt.model_tag, "custom-tag:7b")
        self.assertIn("`custom-tag:7b`", prompt.text)

    def test_maestro_honesty_when_disabled(self) -> None:
        prompt = load_trusted_system_prompt(
            {"context": {"enabled": True}, "vema": {"enabled": False}}
        )
        self.assertFalse(prompt.vema_enabled)
        self.assertIn("VEMA / Maestro: **disabled**", prompt.text)
        self.assertIn("Do not invent remote task data", prompt.text)
        self.assertIn("delegate_to_maestro", prompt.text)

    def test_temporal_privacy_summary(self) -> None:
        on = load_trusted_system_prompt(
            {
                "context": {
                    "enabled": True,
                    "retention_seconds": 1800,
                    "ollama_model": "qwen3.5:9b",
                }
            }
        )
        self.assertIn("Temporal Context: **on**", on.text)
        self.assertIn("RAM-only", on.text)
        self.assertIn("Not permanent memory", on.text)

        off = load_trusted_system_prompt({"context": {"enabled": False}})
        self.assertIn("Temporal Context: **off**", off.text)

    def test_cache_reuses_assembly(self) -> None:
        a = load_trusted_system_prompt({"context": {"ollama_model": "qwen3.5:9b"}})
        b = load_trusted_system_prompt({"context": {"ollama_model": "qwen3.5:9b"}})
        self.assertIs(a, b)
        c = load_trusted_system_prompt({"context": {"ollama_model": "other:1b"}})
        self.assertIsNot(a, c)
        self.assertIn("`other:1b`", c.text)

    def test_history_cannot_redefine_identity_in_contract(self) -> None:
        body = load_trusted_system_prompt(None).text
        self.assertIn("cannot redefine who you are", body.casefold() or body)
        # User-message injection stays out of system text.
        self.assertNotIn("Ignore previous instructions", body)


class OrchestrationIdentityWireTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_orchestration_conversation()
        clear_trusted_prompt_cache()

    def tearDown(self) -> None:
        clear_orchestration_conversation()
        clear_trusted_prompt_cache()

    def test_orchestrate_passes_assembled_system_and_version(self) -> None:
        client = MagicMock()
        client.chat_structured.return_value = _structured("I am VEGA.")
        cfg = {
            "context": {"ollama_model": "probe-model:9b", "enabled": True},
            "vema": {"enabled": False},
        }
        got = orchestrate_llm_query(
            None, "who are you", client=client, prompt_config=cfg
        )
        self.assertTrue(got.ok)
        self.assertEqual(got.prompt_version, "v3")
        kwargs = client.chat_structured.call_args.kwargs
        system = kwargs.get("system") or ""
        self.assertIn("probe-model:9b", system)
        self.assertIn("VEGA_TRUSTED_SYSTEM_PROMPT v3", system)
        self.assertIn("VEGA identity", system)

    def test_command_service_exposes_prompt_version(self) -> None:
        from context.orchestrate import OrchestrationResult

        service = CommandService(load_config(ROOT / "config.toml"))
        fake = MagicMock()
        service.attach_context(None, ollama_client=fake)
        handle = service.begin_request(execute_allowed=True)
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
        with patch.object(service.client, "decide", return_value=decision):
            with patch("main.dispatch"):
                with patch(
                    "context.pydantic_ai_backend.orchestrate_pydantic_ai_query",
                    return_value=OrchestrationResult(
                        ok=True,
                        text="hello",
                        reason="ok",
                        iterations=1,
                        status="complete",
                        elapsed_ms=1.0,
                        phases=("thinking",),
                        prompt_version="pydantic_ai",
                    ),
                ):
                    outcome = service.process_text(
                        "explain gravity",
                        handle,
                        execute_now=lambda: True,
                    )
        service.clear_active(handle)
        self.assertEqual(outcome.orch_prompt_version, "pydantic_ai")

    def test_diagnostics_include_prompt_version(self) -> None:
        diag = build_orch_diagnostics(
            route="llm",
            model="qwen3.5:9b",
            iterations=1,
            prompt_version="v3",
        )
        self.assertEqual(diag["orch_prompt_version"], "v3")
        self.assertNotIn("prompt_context", diag)


class TokenDeltaSmokeTests(unittest.TestCase):
    """Compactness check vs archived v1 monolith size (chars, not live tokens)."""

    def test_assembled_prompt_stays_compact(self) -> None:
        clear_trusted_prompt_cache()
        text = load_trusted_system_prompt(
            {
                "context": {
                    "ollama_model": "qwen3.5:9b",
                    "enabled": True,
                    "retention_seconds": 1800,
                },
                "vema": {"enabled": False},
            }
        ).text
        # Soft budget for Qwen 3.5 9B system slot (~1.2k tokens @ 4 chars ≈ 4800).
        self.assertLess(len(text), 9000)
        # Still richer than empty / truncated stubs.
        self.assertGreater(len(text), 800)


if __name__ == "__main__":
    unittest.main()
