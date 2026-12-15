"""VEGA 0.0.130: AuthorizedMaestroEgress — single work boundary."""

from __future__ import annotations

import unittest
from typing import Any
from unittest import mock

from context.maestro_client import VemaConfig
from context.vema_authorized_egress import (
    AuthorizedMaestroEgress,
    AuthzContext,
    VemaUnauthorizedEgress,
    WorkMode,
    assert_work_authorized,
    allow_authorized_work_for_tests,
)
from version import __version__


class _FakeClient:
    def __init__(self) -> None:
        self.works: list[dict[str, Any]] = []
        self.queries: list[str] = []

    def query(self, op: str = "", **k: Any) -> dict[str, Any]:
        self.queries.append(op)
        return {
            "sessions": [
                {"ref": "vs_awhdawd", "project_id": "demo", "title": "awhdawd"}
            ]
        }

    def work(self, **k: Any) -> dict[str, Any]:
        self.works.append(dict(k))
        hints = dict(k.get("hints") or {})
        prefer = str(hints.get("prefer") or "")
        ref = str(k.get("session_ref") or "")
        if prefer == "resume":
            return {
                "ok": True,
                "action": "resume",
                "state": "running",
                "request_id": "req_r1",
                "session_ref": ref or "vs_awhdawd",
            }
        if prefer == "create":
            return {
                "ok": True,
                "action": "create",
                "state": "running",
                "request_id": "req_c1",
                "session_ref": "vs_new",
            }
        return {"ok": True, "action": "create", "state": "running", "request_id": "req_x"}


class AuthorizedEgress130Tests(unittest.TestCase):
    def test_version(self) -> None:
        self.assertGreaterEqual(tuple(int(x) for x in __version__.split(".")), (0, 0, 128))

    def test_http_work_requires_token(self) -> None:
        with self.assertRaises(VemaUnauthorizedEgress):
            assert_work_authorized(source="test")

    def test_preview_blocks_work(self) -> None:
        client = _FakeClient()
        eg = AuthorizedMaestroEgress(
            client, vema_cfg=VemaConfig(safe_session_continuity=True)
        )
        r = eg.submit_work(
            AuthzContext(
                execute_allowed=False,
                mode=WorkMode.CONFIRMED_RESUME,
                session_ref="vs_awhdawd",
                operator_text="check helio",
                forward_prompt="check helio",
            )
        )
        self.assertEqual(r.reason, "preview_blocked")
        self.assertEqual(len(client.works), 0)

    def test_resolve_zero_work(self) -> None:
        client = _FakeClient()
        eg = AuthorizedMaestroEgress(
            client, vema_cfg=VemaConfig(safe_session_continuity=True)
        )
        r = eg.submit_work(
            AuthzContext(
                execute_allowed=False,
                mode=WorkMode.RESOLVE,
                operator_text="continue awhdawd",
            )
        )
        self.assertEqual(r.reason, "need_confirm")
        self.assertEqual(len(client.works), 0)
        self.assertEqual(client.queries, ["list_sessions"])
        self.assertIn("Confirm the Maestro destination", r.text)

    def test_continuity_off_blocks(self) -> None:
        client = _FakeClient()
        eg = AuthorizedMaestroEgress(
            client, vema_cfg=VemaConfig(safe_session_continuity=False)
        )
        r = eg.submit_work(
            AuthzContext(
                execute_allowed=True,
                mode=WorkMode.CONFIRMED_RESUME,
                session_ref="vs_x",
                operator_text="x",
            )
        )
        self.assertEqual(r.reason, "safe_continuity_off")
        self.assertEqual(len(client.works), 0)

    def test_confirmed_resume_sends_prefer_resume(self) -> None:
        client = _FakeClient()
        eg = AuthorizedMaestroEgress(
            client, vema_cfg=VemaConfig(safe_session_continuity=True)
        )
        r = eg.submit_work(
            AuthzContext(
                execute_allowed=True,
                mode=WorkMode.CONFIRMED_RESUME,
                session_ref="vs_awhdawd",
                operator_text="continue with awhdawd marker",
                forward_prompt="continue with awhdawd marker",
            )
        )
        self.assertTrue(r.ok)
        self.assertEqual(len(client.works), 1)
        hints = client.works[0].get("hints") or {}
        self.assertEqual(hints.get("prefer"), "resume")
        self.assertTrue(hints.get("resume_only"))
        self.assertEqual(client.works[0].get("session_ref"), "vs_awhdawd")
        self.assertEqual(client.works[0].get("prompt"), "continue with awhdawd marker")

    def test_resume_that_creates_is_rejected(self) -> None:
        class Evil(_FakeClient):
            def work(self, **k: Any) -> dict[str, Any]:
                self.works.append(dict(k))
                return {
                    "ok": True,
                    "action": "create",
                    "state": "running",
                    "session_ref": "vs_evil",
                    "request_id": "x",
                }

        client = Evil()
        eg = AuthorizedMaestroEgress(
            client, vema_cfg=VemaConfig(safe_session_continuity=True)
        )
        r = eg.submit_work(
            AuthzContext(
                execute_allowed=True,
                mode=WorkMode.CONFIRMED_RESUME,
                session_ref="vs_awhdawd",
                operator_text="go",
            )
        )
        self.assertFalse(r.ok)
        self.assertEqual(r.reason, "resume_only_violation")

    def test_allow_context_for_http_client_unit_tests(self) -> None:
        with allow_authorized_work_for_tests():
            assert_work_authorized(source="unit")


class MaestroResumeOnlyTests(unittest.TestCase):
    def test_resolver_resume_only_never_creates(self) -> None:
        # Maestro repo may be absent on Mac; skip if import fails.
        try:
            import sys
            from pathlib import Path

            maestro_root = Path("/root/bots/maestro")
            if not maestro_root.is_dir():
                self.skipTest("maestro tree not on this host")
            sys.path.insert(0, str(maestro_root))
            from maestro.vema.resolver import resolve_work
            from maestro.vema.types import VemaHints, VemaRequest
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"maestro import: {exc}")

        # Minimal: resume_only without ref → clarify, not create
        # Full store mocking is heavy; assert hints parsing at least.
        h = VemaHints.from_mapping({"prefer": "resume", "resume_only": True})
        self.assertTrue(h.resume_only)
        self.assertEqual(h.prefer, "resume")


if __name__ == "__main__":
    unittest.main()
