"""VEGA 0.0.131: Python-owned VEMA confirmation + MQ recovery (fake gateway)."""

from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from context.maestro_client import VemaConfig
from context.message_queue import MessageQueue, QueueItem
from context.vema_authorized_egress import (
    AuthorizedMaestroEgress,
    AuthzContext,
    WorkMode,
)
from context.vema_confirmation import (
    extract_operator_marker,
    filter_candidates_for_operator,
    get_confirmation_machine,
    marker_matches_session,
    normalize_session_rows,
    reset_confirmation_machine_for_tests,
    session_has_verified_meta,
)
from context.vema_session_binding import reset_session_binding_store_for_tests
from version import __version__


class _FakeGateway:
    def __init__(self, sessions: list[dict[str, Any]] | None = None) -> None:
        self.sessions = list(sessions or [])
        self.works: list[dict[str, Any]] = []
        self.queries: list[str] = []

    def query(self, op: str = "", **k: Any) -> dict[str, Any]:
        self.queries.append(op)
        return {"sessions": list(self.sessions)}

    def work(self, **k: Any) -> dict[str, Any]:
        self.works.append(dict(k))
        hints = dict(k.get("hints") or {})
        if hints.get("prefer") == "resume" and hints.get("resume_only"):
            return {
                "ok": True,
                "action": "resume",
                "state": "running",
                "request_id": "req_r",
                "session_ref": k.get("session_ref") or "",
            }
        if hints.get("prefer") == "create":
            return {
                "ok": True,
                "action": "create",
                "state": "running",
                "request_id": "req_c",
                "session_ref": "vs_new",
            }
        return {"ok": False, "action": "rejected", "state": "failed"}


def _store() -> Any:
    td = tempfile.TemporaryDirectory()
    path = Path(td.name) / "bindings.json"
    store = reset_session_binding_store_for_tests(path)
    reset_confirmation_machine_for_tests(store)
    # Keep tempdir alive on store
    store._tmp = td  # type: ignore[attr-defined]
    return store


class Version131Tests(unittest.TestCase):
    def test_version(self) -> None:
        self.assertEqual(__version__, "0.0.137")


class MarkerAndMetaTests(unittest.TestCase):
    def test_awhdawd_is_marker_not_ref(self) -> None:
        self.assertEqual(extract_operator_marker("continue awhdawd please"), "awhdawd")
        self.assertFalse(
            session_has_verified_meta({"ref": "awhdawd", "title": "awhdawd"})
        )
        self.assertTrue(
            session_has_verified_meta(
                {"ref": "vs_abc123deadbeef", "title": "awhdawd", "project_id": "demo"}
            )
        )

    def test_marker_match_exact_title(self) -> None:
        row = {
            "ref": "vs_abc123deadbeef",
            "title": "awhdawd",
            "project_id": "demo",
        }
        self.assertTrue(marker_matches_session(row, "awhdawd"))
        self.assertFalse(marker_matches_session(row, "other"))

    def test_filter_fail_closed_unresolved_marker(self) -> None:
        sessions = normalize_session_rows(
            {
                "sessions": [
                    {"ref": "vs_one", "title": "(untitled)", "project_id": ""},
                    {"ref": "vs_two", "title": "Helio notes", "project_id": "helio"},
                ]
            }
        )
        matched, marker, reason = filter_candidates_for_operator(
            sessions, operator_text="continue awhdawd"
        )
        self.assertEqual(marker, "awhdawd")
        self.assertEqual(reason, "marker_unresolved")
        self.assertEqual(matched, [])

    def test_filter_exact_marker_hit(self) -> None:
        sessions = normalize_session_rows(
            {
                "sessions": [
                    {
                        "ref": "vs_awhdawd00000001",
                        "title": "awhdawd",
                        "project_id": "demo",
                        "host": "lu-zero",
                    },
                    {
                        "ref": "vs_other000000002",
                        "title": "noise",
                        "project_id": "x",
                    },
                ]
            }
        )
        matched, marker, reason = filter_candidates_for_operator(
            sessions, operator_text="resume awhdawd"
        )
        self.assertEqual(reason, "")
        self.assertEqual(marker, "awhdawd")
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["ref"], "vs_awhdawd00000001")


class ConfirmationMachineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = _store()
        self.machine = get_confirmation_machine()

    def test_resolve_then_confirm_binds_without_llm(self) -> None:
        txn = self.machine.begin_candidates(
            candidates=[
                {
                    "ref": "vs_awhdawd00000001",
                    "title": "awhdawd",
                    "project_id": "demo",
                }
            ],
            prompt="continue awhdawd",
            original_user_text="continue awhdawd",
            marker="awhdawd",
        )
        self.assertEqual(txn.phase, "candidates_pending")
        # Ordinary chat must not clear pending.
        self.assertIsNone(self.machine.try_handle_utterance("what time is it?"))
        self.assertIsNotNone(self.store.get_pending())
        # Explicit yes binds in Python.
        handled = self.machine.try_handle_utterance("yes", execute_allowed=False)
        assert handled is not None
        self.assertEqual(handled.action, "bound")
        active = self.store.get_active()
        assert active is not None
        self.assertEqual(active.session_ref, "vs_awhdawd00000001")
        self.assertIsNone(self.store.get_pending())

    def test_reject_clears_pending(self) -> None:
        self.machine.begin_candidates(
            candidates=[{"ref": "vs_x", "title": "T", "project_id": "p"}],
            prompt="x",
            original_user_text="x",
        )
        handled = self.machine.reject()
        self.assertEqual(handled.action, "cancelled")
        self.assertIsNone(self.store.get_pending())

    def test_repeated_confirm_without_pending(self) -> None:
        handled = self.machine.confirm(ordinal=1, execute_allowed=False)
        self.assertEqual(handled.action, "rejected")

    def test_select_then_confirm_ui_path(self) -> None:
        self.machine.begin_candidates(
            candidates=[
                {"ref": "vs_a", "title": "A", "project_id": "p"},
                {"ref": "vs_b", "title": "B", "project_id": "p"},
            ],
            prompt="go",
            original_user_text="go",
        )
        sel = self.machine.select_candidate(2)
        self.assertEqual(sel.action, "need_confirm")
        handled = self.machine.confirm(execute_allowed=False)
        self.assertEqual(handled.action, "bound")
        self.assertEqual(self.store.get_active().session_ref, "vs_b")

    def test_execute_requires_authorization_ticket(self) -> None:
        self.machine.begin_candidates(
            candidates=[{"ref": "vs_a", "title": "A", "project_id": "p"}],
            prompt="do work",
            original_user_text="do work",
        )
        handled = self.machine.confirm(ordinal=1, execute_allowed=True)
        self.assertEqual(handled.action, "execute_resume")
        self.assertTrue(handled.execute_authorized)
        auth = self.machine.consume_execute_auth()
        assert auth is not None
        self.assertEqual(auth.session_ref, "vs_a")
        self.assertTrue(auth.consumed)
        self.assertIsNone(self.machine.consume_execute_auth())


class EgressPreviewAndMarkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = _store()

    def test_preview_resolve_never_works(self) -> None:
        client = _FakeGateway(
            [
                {
                    "ref": "vs_awhdawd00000001",
                    "title": "awhdawd",
                    "project_id": "demo",
                }
            ]
        )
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
        self.assertTrue(r.raw.get("candidates"))

    def test_invalid_marker_fail_closed(self) -> None:
        client = _FakeGateway(
            [{"ref": "vs_other", "title": "Helio", "project_id": "h"}]
        )
        eg = AuthorizedMaestroEgress(
            client, vema_cfg=VemaConfig(safe_session_continuity=True)
        )
        r = eg.submit_work(
            AuthzContext(
                execute_allowed=True,
                mode=WorkMode.RESOLVE,
                operator_text="continue awhdawd",
            )
        )
        self.assertEqual(r.reason, "marker_unresolved")
        self.assertEqual(len(client.works), 0)

    def test_confirmed_resume_still_resume_only(self) -> None:
        client = _FakeGateway()
        eg = AuthorizedMaestroEgress(
            client, vema_cfg=VemaConfig(safe_session_continuity=True)
        )
        r = eg.submit_work(
            AuthzContext(
                execute_allowed=True,
                mode=WorkMode.CONFIRMED_RESUME,
                session_ref="vs_awhdawd00000001",
                operator_text="continue awhdawd",
                forward_prompt="continue awhdawd",
            )
        )
        self.assertTrue(r.ok)
        hints = client.works[0]["hints"]
        self.assertEqual(hints.get("prefer"), "resume")
        self.assertTrue(hints.get("resume_only"))


class MqRecoveryTests(unittest.TestCase):
    def test_rejected_without_audio_releases_mq(self) -> None:
        done = threading.Event()
        seen: list[str] = []

        def runner(item: QueueItem) -> dict[str, Any]:
            return {
                "state": "Rejected",
                "result_text": "UnexpectedModelBehavior",
                "skip_speech": True,
                "request_id": item.request_id,
            }

        def waiter(item: QueueItem, cancel: threading.Event) -> str:
            del item, cancel
            seen.append("waiter_called")
            time.sleep(30)
            return "timeout"

        q = MessageQueue(turn_runner=runner, speech_waiter=waiter)
        q.enqueue("boom", execute_allowed=False, kind="text", source="test")

        def watch() -> None:
            # Wait until idle (pending+active cleared)
            deadline = time.time() + 3.0
            while time.time() < deadline:
                snap = q.snapshot()
                if int(snap.get("pending_count") or 0) == 0 and not snap.get(
                    "active_request_id"
                ):
                    done.set()
                    return
                time.sleep(0.05)

        threading.Thread(target=watch, daemon=True).start()
        self.assertTrue(done.wait(2.5), "MQ failed to release after Rejected")
        self.assertEqual(seen, [], "speech waiter must be skipped for Rejected")
        q.shutdown()


class SessionContinuityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = _store()
        self.machine = get_confirmation_machine()

    def test_binding_survives_ordinary_chat(self) -> None:
        self.machine.begin_candidates(
            candidates=[{"ref": "vs_a", "title": "A", "project_id": "p"}],
            prompt="a",
            original_user_text="a",
        )
        self.machine.confirm(ordinal=1, execute_allowed=False)
        self.assertIsNone(self.machine.try_handle_utterance("tell me a joke"))
        self.assertEqual(self.store.get_active().session_ref, "vs_a")


if __name__ == "__main__":
    unittest.main()
