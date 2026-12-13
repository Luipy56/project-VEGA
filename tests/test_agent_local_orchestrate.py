"""Tests for Agent Local orchestration dispatch (mocked CLI)."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from context.agent_local_client import AgentLocalResult
from context.agent_local_orchestrate import (
    dispatch_orchestrate,
    reset_agent_local_client,
)
from context.orchestrate import clear_orchestration_conversation


class DispatchTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_orchestration_conversation()
        reset_agent_local_client()

    def tearDown(self) -> None:
        clear_orchestration_conversation()
        reset_agent_local_client()

    def test_dispatch_legacy(self) -> None:
        with patch(
            "context.orchestrate.orchestrate_llm_query",
            return_value=MagicMock(ok=True, text="legacy", reason="ok"),
        ) as legacy:
            out = dispatch_orchestrate(
                None,
                "hi",
                prompt_config={"agent": {"backend": "ollama_structured"}},
            )
            legacy.assert_called_once()
            self.assertTrue(out.ok)
            self.assertEqual(out.text, "legacy")

    def test_dispatch_agent_local_answer(self) -> None:
        fake_client = MagicMock()
        fake_client.create_chat.return_value = "chat-1"
        fake_client.run_turn.return_value = AgentLocalResult(
            ok=True,
            text='{"action":"answer","answer":"Hello from harness"}',
            reason="ok",
            chat_id="chat-1",
            model="qwen3.5:9b",
            provider_endpoint="http://127.0.0.1:11434/v1",
            resume_success=True,
            elapsed_ms=12.0,
        )
        fake_client.config.session_persistence = False
        with patch(
            "context.agent_local_orchestrate.get_or_create_agent_local_client",
            return_value=fake_client,
        ):
            out = dispatch_orchestrate(
                None,
                "hello",
                prompt_config={"agent": {"backend": "agent_local"}},
            )
        self.assertTrue(out.ok)
        self.assertIn("Hello from harness", out.text)
        fake_client.create_chat.assert_called_once()
        fake_client.run_turn.assert_called_once()

    def test_dispatch_agent_local_maestro_work_mocked(self) -> None:
        fake_client = MagicMock()
        fake_client.create_chat.return_value = "chat-2"
        fake_client.run_turn.return_value = AgentLocalResult(
            ok=True,
            text=(
                '{"action":"maestro_work","prompt":'
                '"Check RTF.de status without changes"}'
            ),
            reason="ok",
            chat_id="chat-2",
            model="qwen3.5:9b",
            provider_endpoint="http://127.0.0.1:11434/v1",
            resume_success=True,
            elapsed_ms=20.0,
        )
        fake_client.config.session_persistence = False
        tool = MagicMock(
            ok=True,
            text="Maestro work accepted",
            reason="ok",
            selected_tool="maestro_work",
            client_request_id="abc",
            maestro_request_id="req1",
            session_ref="sess1",
            tool_result_state="running",
        )
        with patch(
            "context.agent_local_orchestrate.get_or_create_agent_local_client",
            return_value=fake_client,
        ), patch(
            "context.agent_local_orchestrate.execute_agent_local_action",
            return_value=tool,
        ) as exec_tool:
            out = dispatch_orchestrate(
                None,
                "ask Maestro to check RTF.de without changes",
                prompt_config={"agent": {"backend": "agent_local"}, "vema": {}},
            )
        self.assertTrue(out.ok)
        self.assertIn("accepted", out.text.casefold())
        exec_tool.assert_called_once()
        action = exec_tool.call_args.args[0]
        self.assertEqual(action.action, "maestro_work")
        self.assertIn("RTF.de", action.prompt)


if __name__ == "__main__":
    unittest.main()
