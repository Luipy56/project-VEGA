"""Host-side request-id checks (no model)."""

from __future__ import annotations

import json
import unittest

from context.pydantic_ai_backend import VegaDeps, _prepare_tool_args
from context.pydantic_ai_ids import (
    RequestLedger,
    constrain_work_prompt,
    request_id_error,
)


class IdTests(unittest.TestCase):
    def test_rejects_project_name(self) -> None:
        err = request_id_error("RTF.de")
        self.assertIsNotNone(err)
        self.assertIn("project", err or "")

    def test_rejects_hyphenated_title(self) -> None:
        self.assertIsNotNone(request_id_error("Helio-3"))

    def test_accepts_req_and_hex(self) -> None:
        self.assertIsNone(request_id_error("req_abc"))
        self.assertIsNone(request_id_error("req_test_001"))
        self.assertIsNone(request_id_error("deadbeef"))

    def test_status_does_not_call_through_on_project_name(self) -> None:
        deps = VegaDeps(ledger=RequestLedger())
        args, err = _prepare_tool_args(
            deps, "maestro_request_status", {"request_id": "RTF.de"}
        )
        self.assertIsNotNone(err)
        payload = json.loads(err or "{}")
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "invalid_request_id")
        self.assertEqual(args["request_id"], "RTF.de")

    def test_empty_status_resolves_last_verified_id(self) -> None:
        ledger = RequestLedger(request_ids=["req_test_001"])
        deps = VegaDeps(ledger=ledger)
        args, err = _prepare_tool_args(deps, "maestro_request_status", {})
        self.assertIsNone(err)
        self.assertEqual(args["request_id"], "req_test_001")
        self.assertTrue(args.get("resolved_from_ledger"))

    def test_constrain_replaces_expanded_essay(self) -> None:
        user = "Investigate Helio-3."
        essay = (
            "Look up Helio-3 as a nuclear fusion isotope, its properties, "
            "applications, and significance in physics research. " * 3
        )
        self.assertEqual(constrain_work_prompt(user, essay), user)

    def test_status_resolves_labeled_project_name(self) -> None:
        ledger = RequestLedger()
        ledger.remember_payload('{"ok": true, "request_id": "req_gui_001"}')
        ledger.remember_user_label("req_gui_001", "Investigate RTF.de.")
        deps = VegaDeps(ledger=ledger, original_user_text="Has the RTF.de investigation finished?")
        args, err = _prepare_tool_args(
            deps, "maestro_request_status", {"request_id": "RTF.de"}
        )
        self.assertIsNone(err)
        self.assertEqual(args["request_id"], "req_gui_001")


if __name__ == "__main__":
    unittest.main()
