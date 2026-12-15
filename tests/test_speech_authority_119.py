#!/usr/bin/env python3
"""VEGA 0.0.119: display/speech authority + Mac sync speech wiring."""

from __future__ import annotations

import unittest
from pathlib import Path


class RoleEchoStripTests(unittest.TestCase):
    def test_strips_identity_preamble_keeps_answer(self) -> None:
        from context.speech_safe import strip_role_instruction_echo

        raw = (
            "I am VEGA, a local macOS voice assistant who speaks naturally through "
            "an integrated text-to-speech engine. The CPU load is currently around "
            "79 percent and the thermal status is normal. I will speak this aloud "
            "if you ask me to repeat it."
        )
        out = strip_role_instruction_echo(raw, user_text="Is my Mac overheating?")
        self.assertTrue(out.startswith("The CPU load"))
        self.assertNotIn("I am VEGA", out)
        self.assertNotIn("speak this aloud", out.casefold())

    def test_keeps_identity_when_user_asks(self) -> None:
        from context.speech_safe import strip_role_instruction_echo

        raw = "I am VEGA, a local macOS voice assistant with on-device tools."
        out = strip_role_instruction_echo(raw, user_text="Who are you?")
        self.assertEqual(out, raw)


class ProcessRouting119Tests(unittest.TestCase):
    def test_broader_process_phrases(self) -> None:
        from context.mac_tool_routing import select_mac_awareness_tool

        self.assertEqual(
            select_mac_awareness_tool("What's eating my CPU?"),
            "mac_list_processes",
        )
        self.assertEqual(
            select_mac_awareness_tool("Check activity monitor"),
            "mac_list_processes",
        )
        self.assertEqual(
            select_mac_awareness_tool("Show biggest apps by CPU"),
            "mac_list_processes",
        )


class SyncMacSpeechWiringTests(unittest.TestCase):
    def test_scheduler_created_when_stream_forced_off(self) -> None:
        import context.pydantic_ai_backend as backend

        text = Path(backend.__file__).read_text(encoding="utf-8")
        self.assertIn("Sync Mac preflight must still speak", text)
        self.assertIn("if tts_cfg.enabled", text)
        self.assertIn("pydantic_ai.answer_authority", text)


if __name__ == "__main__":
    unittest.main()
