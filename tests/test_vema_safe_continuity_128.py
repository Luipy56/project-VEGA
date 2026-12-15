"""VEGA 0.0.128: safe session continuity — model cannot route."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from context.maestro_client import VemaConfig
from context.vema_safe_routing import (
    assert_model_cannot_route,
    build_pending_from_query,
    decide_safe_work,
    sanitize_model_work_args,
)
from context.vema_session_binding import (
    reset_session_binding_store_for_tests,
)


class SafeContinuity128Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        path = Path(self._tmpdir.name) / "bindings.json"
        self.store = reset_session_binding_store_for_tests(path)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_flag_defaults_off(self) -> None:
        cfg = VemaConfig.from_mapping({})
        self.assertFalse(cfg.safe_session_continuity)
        from version import __version__

        self.assertGreaterEqual(tuple(int(x) for x in __version__.split(".")), (0, 0, 128))

    def test_sanitize_strips_model_routing(self) -> None:
        s = sanitize_model_work_args(
            prompt="check helio",
            session_ref="vs_evil",
            force_create=True,
            client_request_id="abc",
        )
        self.assertEqual(s.model_session_ref_ignored, "vs_evil")
        self.assertTrue(s.model_force_create_ignored)
        self.assertEqual(s.client_request_id, "abc")

    def test_malicious_session_ref_does_not_authorize_resume(self) -> None:
        d = decide_safe_work(
            store=self.store,
            prompt="continue work",
            original_user_text="continue work",
            model_session_ref="vs_wrong_project",
            model_force_create=False,
        )
        self.assertEqual(d.action, "need_resolve")
        self.assertEqual(d.ignored_model_session_ref, "vs_wrong_project")
        self.assertIsNone(d.binding)

    def test_malicious_force_create_does_not_authorize_create(self) -> None:
        d = decide_safe_work(
            store=self.store,
            prompt="new session please",
            original_user_text="investigate rtf",
            model_session_ref="",
            model_force_create=True,
        )
        self.assertEqual(d.action, "need_resolve")
        self.assertTrue(d.ignored_model_force_create)
        # Create only after explicit user confirmation while pending.
        pending = build_pending_from_query(
            sessions_payload={"sessions": [{"ref": "vs_a", "project_id": "a"}]},
            prompt="investigate rtf",
            original_user_text="investigate rtf",
        )
        self.store.set_pending(pending)
        d2 = decide_safe_work(
            store=self.store,
            prompt="investigate rtf",
            original_user_text="create",
            model_force_create=False,
        )
        self.assertEqual(d2.action, "execute_create")
        self.assertIsNotNone(d2.binding)
        assert d2.binding is not None
        self.assertEqual(d2.binding.mode, "create")

    def test_resolve_confirm_resume(self) -> None:
        pending = build_pending_from_query(
            sessions_payload={
                "sessions": [
                    {
                        "ref": "vs_helio",
                        "project_id": "helio3",
                        "title": "Helio thread",
                    }
                ]
            },
            prompt="continue helio",
            original_user_text="continue helio",
        )
        self.store.set_pending(pending)
        d = decide_safe_work(
            store=self.store,
            prompt="continue helio",
            original_user_text="yes",
            model_session_ref="vs_attacker",
            model_force_create=True,
        )
        self.assertEqual(d.action, "execute_resume")
        assert d.binding is not None
        self.assertEqual(d.binding.session_ref, "vs_helio")
        self.assertEqual(d.ignored_model_session_ref, "vs_attacker")
        self.assertTrue(d.ignored_model_force_create)
        # Follow-up uses confirmed binding without re-resolve.
        d2 = decide_safe_work(
            store=self.store,
            prompt="and check logs",
            original_user_text="and check logs",
            model_session_ref="vs_other",
        )
        self.assertEqual(d2.action, "execute_resume")
        assert d2.binding is not None
        self.assertEqual(d2.binding.session_ref, "vs_helio")

    def test_mru_is_not_confirmed_binding(self) -> None:
        from context.vema_session_cache import get_maestro_session_cache

        get_maestro_session_cache().clear()
        get_maestro_session_cache().remember(
            session_ref="vs_mru_only", topic="cached"
        )
        d = decide_safe_work(
            store=self.store,
            prompt="continue",
            original_user_text="continue",
            model_session_ref="vs_mru_only",
        )
        self.assertEqual(d.action, "need_resolve")

    def test_assert_helper_blocks_model_route(self) -> None:
        with self.assertRaises(AssertionError):
            assert_model_cannot_route(
                model_session_ref="vs_x",
                model_force_create=False,
                used_session_ref="vs_x",
                used_prefer_create=False,
            )
        with self.assertRaises(AssertionError):
            assert_model_cannot_route(
                model_session_ref="",
                model_force_create=True,
                used_session_ref=None,
                used_prefer_create=True,
            )

    def test_tool_path_ignores_model_when_flag_on(self) -> None:
        from context.agent_local_tools import _tool_maestro_work

        class StubClient:
            def __init__(self) -> None:
                self.work_calls: list[dict[str, Any]] = []
                self.queries: list[str] = []

            def query(self, op: str = "", **kwargs: Any) -> dict[str, Any]:
                self.queries.append(op)
                return {
                    "sessions": [
                        {
                            "ref": "vs_ok",
                            "project_id": "ok",
                            "title": "OK thread",
                        }
                    ]
                }

            def work(self, **kwargs: Any) -> dict[str, Any]:
                self.work_calls.append(dict(kwargs))
                return {
                    "ok": True,
                    "state": "queued",
                    "action": "resume",
                    "request_id": "req1",
                    "message": "enqueue:queued",
                    "data": {
                        "session_ref": kwargs.get("session_ref") or "vs_ok",
                        "action": "resume",
                    },
                }

        stub = StubClient()
        cfg = VemaConfig(
            enabled=True,
            transport="stub",
            smart_session_client=True,
            safe_session_continuity=True,
        )
        with mock.patch(
            "context.agent_local_tools._client_or_error",
            return_value=(stub, cfg),
        ):
            # First call: resolve only
            r1 = _tool_maestro_work(
                {"vema": {"safe_session_continuity": True}},
                prompt="check project",
                session_ref="vs_evil",
                force_create=True,
                original_user_text="check project",
            )
            self.assertEqual(r1.tool_result_state, "need_confirm")
            self.assertEqual(stub.queries, ["list_sessions"])
            self.assertEqual(stub.work_calls, [])
            # Confirm
            r2 = _tool_maestro_work(
                {"vema": {"safe_session_continuity": True}},
                prompt="check project",
                session_ref="vs_evil",
                force_create=True,
                original_user_text="yes",
            )
            self.assertTrue(r2.ok)
            self.assertEqual(len(stub.work_calls), 1)
            call = stub.work_calls[0]
            self.assertEqual(call.get("session_ref"), "vs_ok")
            hints = call.get("hints") or {}
            self.assertNotEqual(hints.get("prefer"), "create")


if __name__ == "__main__":
    unittest.main()
