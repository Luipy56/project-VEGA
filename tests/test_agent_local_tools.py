"""Unit tests for Agent Local JSON actions and routing guards."""

from __future__ import annotations

import unittest

from context.agent_local_tools import (
    parse_agent_local_action,
    _looks_like_list_sessions,
)


class ParseActionTests(unittest.TestCase):
    def test_parse_maestro_work(self) -> None:
        raw = (
            '{"action":"maestro_work","prompt":'
            '"Check RTF.de status without changes"}'
        )
        action = parse_agent_local_action(raw)
        assert action is not None
        self.assertEqual(action.action, "maestro_work")
        self.assertIn("RTF.de", action.prompt)

    def test_parse_answer_fence(self) -> None:
        raw = '```json\n{"action":"answer","answer":"Hello"}\n```'
        action = parse_agent_local_action(raw)
        assert action is not None
        self.assertEqual(action.action, "answer")
        self.assertEqual(action.answer, "Hello")

    def test_legacy_delegate_query_project_becomes_work(self) -> None:
        raw = (
            '{"status":"delegate_to_maestro","answer":null,'
            '"maestro_request":{"kind":"query","prompt":'
            '"Investigate Helio-3 The Lab status read-only"}}'
        )
        action = parse_agent_local_action(raw)
        assert action is not None
        self.assertEqual(action.action, "maestro_work")

    def test_legacy_delegate_explicit_list_sessions(self) -> None:
        raw = (
            '{"status":"delegate_to_maestro","answer":null,'
            '"maestro_request":{"kind":"query","prompt":'
            '"List active sessions please"}}'
        )
        action = parse_agent_local_action(raw)
        assert action is not None
        self.assertEqual(action.action, "maestro_list_sessions")

    def test_list_sessions_detector(self) -> None:
        self.assertTrue(_looks_like_list_sessions("list sessions now"))
        self.assertFalse(
            _looks_like_list_sessions("check RTF.de project status without changes")
        )


class BackendNameTests(unittest.TestCase):
    def test_backend_selection(self) -> None:
        from context.agent_local_client import agent_backend_name

        self.assertEqual(
            agent_backend_name({"agent": {"backend": "agent_local"}}),
            "agent_local",
        )
        self.assertEqual(
            agent_backend_name({"agent": {"backend": "ollama_structured"}}),
            "ollama_structured",
        )
        self.assertEqual(agent_backend_name({}), "ollama_structured")
        self.assertEqual(
            agent_backend_name({"agent_local": {"enabled": True}}),
            "agent_local",
        )


class LocalOnlyTests(unittest.TestCase):
    def test_rejects_remote_endpoint(self) -> None:
        from context.agent_local_client import (
            AgentLocalConfig,
            AgentLocalError,
            validate_local_only,
        )

        cfg = AgentLocalConfig(
            base_url="http://amvara8.example:11434",
            local_only=True,
        )
        with self.assertRaises(AgentLocalError):
            validate_local_only(cfg)

    def test_accepts_loopback(self) -> None:
        from context.agent_local_client import AgentLocalConfig, validate_local_only

        cfg = AgentLocalConfig(base_url="http://127.0.0.1:11434", local_only=True)
        self.assertTrue(validate_local_only(cfg).endswith("/v1"))


if __name__ == "__main__":
    unittest.main()
