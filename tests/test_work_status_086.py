"""Host status lookup and compaction fact retention (no live model)."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from context.conversation_session import (
    SessionConfig,
    dropped_user_facts,
    get_session,
    maybe_compact,
    reset_session_for_tests,
)
from context.pydantic_ai_backend import (
    active_pydantic_conversation_id,
    ledger_for,
    orchestrate_pydantic_ai_query,
    reset_pydantic_ai_session,
)
from context.pydantic_ai_ids import constrain_work_prompt
from context.vema_mocks import mock_handlers, reset_mocks


class FactTests(unittest.TestCase):
    def test_dropped_user_line_is_kept_verbatim(self) -> None:
        reset_session_for_tests()
        fact = SimpleNamespace(kind="user", parts=["my desk code is azure-9"])
        pads = [
            SimpleNamespace(kind="user", parts=["pad " + ("q" * 500)])
            for _ in range(8)
        ]
        conv = SimpleNamespace(messages=[fact, *pads], conversation_id="c")
        cfg = SessionConfig(
            num_ctx=400, compact_high=0.4, compact_low=0.2, keep_recent_turns=2
        )
        maybe_compact(conv, cfg=cfg, summarizer=lambda _t: "short summary")
        self.assertIn("azure-9", get_session().summary)
        self.assertIn("azure-9", dropped_user_facts([fact]))


class StatusHostTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_mocks()
        reset_session_for_tests()
        reset_pydantic_ai_session()

    def test_status_without_id_does_not_delegate(self) -> None:
        result = orchestrate_pydantic_ai_query(
            None,
            "Has the Trucklog investigation finished?",
            mock_handlers=mock_handlers(),
        )
        log = (result.raw or {}).get("tool_log") or []
        names = [item[0] for item in log]
        self.assertNotIn("maestro_work", names)
        self.assertNotIn("maestro_request_status", names)
        self.assertIn("request id", (result.text or "").casefold())

    def test_status_uses_ledger_and_fresh_state(self) -> None:
        cid = active_pydantic_conversation_id()
        ledger = ledger_for(cid)
        ledger.remember_payload('{"ok": true, "request_id": "req_gui_002"}')
        ledger.remember_user_label("req_gui_002", "Investigate Trucklog.")
        result = orchestrate_pydantic_ai_query(
            None,
            "Has the Trucklog investigation finished?",
            mock_handlers=mock_handlers(),
        )
        log = (result.raw or {}).get("tool_log") or []
        self.assertTrue(log)
        self.assertEqual(log[0][0], "maestro_request_status")
        self.assertEqual(log[0][1].get("request_id"), "req_gui_002")
        low = (result.text or "").casefold()
        self.assertIn("completed", low)
        self.assertNotIn("still running", low)

    def test_detailed_user_task_is_not_replaced_by_a_short_generic(self) -> None:
        user = (
            "Investigate Helio-3. Keep the public API. "
            "Do not redesign it. Report blockers only."
        )
        essay = "Helio-3 is a fusion isotope. " * 20
        kept = constrain_work_prompt(user, essay)
        self.assertIn("public API", kept)
        self.assertIn("Helio-3", kept)


if __name__ == "__main__":
    unittest.main()
