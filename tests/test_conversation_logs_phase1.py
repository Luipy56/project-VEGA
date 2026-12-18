"""Conversational transcript logging (Phase 1 acceptance)."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from listen import logging_util


class ConversationLogTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.env = mock.patch.dict(
            os.environ,
            {
                "VEGA_LOG_DIR": self._tmpdir.name,
                "VEGA_LOG_TRANSCRIPTS": "1",
                "VEGA_RUN_ID": "test-conv-logs",
            },
            clear=False,
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_sanitize_keeps_user_and_assistant_when_transcripts_on(self) -> None:
        cleaned = logging_util.sanitize_fields(
            {
                "user_said": "my favorite color is blue",
                "assistant_said": "Your favorite color is blue.",
                "token": "secret-value",
                "user_text": "also visible under transcripts",
            }
        )
        self.assertEqual(cleaned["user_said"], "my favorite color is blue")
        self.assertEqual(cleaned["assistant_said"], "Your favorite color is blue.")
        self.assertEqual(cleaned["user_text"], "also visible under transcripts")
        self.assertEqual(cleaned["token"], "[redacted]")

    def test_sanitize_lengths_only_when_transcripts_off(self) -> None:
        with mock.patch.dict(
            os.environ,
            {"VEGA_LOG_TRANSCRIPTS": "0", "VEGA_CORE_DIAG": "0"},
            clear=False,
        ):
            cleaned = logging_util.sanitize_fields(
                {"user_said": "hello there", "assistant_said": "hi"}
            )
        self.assertEqual(cleaned["user_said_len"], len("hello there"))
        self.assertEqual(cleaned["assistant_said_len"], len("hi"))
        self.assertNotIn("user_said", cleaned)

    def test_exchange_writes_jsonl_and_txt(self) -> None:
        logging_util.log_conversation_exchange(
            user_said="what did I say",
            assistant_said="You mentioned nebula-9.",
            source="unit",
        )
        day = logging_util.day_dir()
        jsonl = day / "conversation.jsonl"
        txt = day / "conversation.txt"
        self.assertTrue(jsonl.is_file())
        self.assertTrue(txt.is_file())
        body = jsonl.read_text(encoding="utf-8")
        self.assertIn("conversation.exchange", body)
        self.assertIn("what did I say", body)
        self.assertIn("nebula-9", body)
        plain = txt.read_text(encoding="utf-8")
        self.assertIn("USER: what did I say", plain)
        self.assertIn("VEGA: You mentioned nebula-9.", plain)

    def test_record_vega_turn_logs_exchange(self) -> None:
        from context.orchestrate import record_vega_turn

        record_vega_turn("favorite fruit is mango", "You said mango.")
        body = (logging_util.day_dir() / "conversation.jsonl").read_text(encoding="utf-8")
        self.assertIn("favorite fruit is mango", body)
        self.assertIn("You said mango.", body)
        plain = (logging_util.day_dir() / "conversation.txt").read_text(encoding="utf-8")
        self.assertIn("USER: favorite fruit is mango", plain)


if __name__ == "__main__":
    unittest.main()
