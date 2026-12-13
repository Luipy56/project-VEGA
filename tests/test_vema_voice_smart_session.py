"""Regression: live voice/wake path must use work() without prefer=create."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.maestro_client import HttpMaestroClient, StubMaestroClient, VemaConfig
from context.router import answer_vema_query
from context.vema_sanitize import VemaSanitizeResult
from main import CommandService, load_config
from context.buffer import ContextConfig, TemporalBuffer
from context.router import VEMA_INTENT


def _ok_sanitize() -> VemaSanitizeResult:
    return VemaSanitizeResult(
        ok=True,
        title="Helio Lab continuity",
        prompt=(
            "READ-ONLY Helio-3 The Lab continuity check on the existing session. "
            "Reply with one short ACK only. Do not mutate anything."
        ),
        reason="ok",
        model="test",
        elapsed_ms=3.0,
    )


class _RecordingHttp(HttpMaestroClient):
    """Http client that records the work body without network I/O."""

    def __init__(self) -> None:
        # bypass real config token requirements by not calling super init fully
        self.config = VemaConfig(
            enabled=True,
            transport="http",
            base_url="http://127.0.0.1:9",
            token="test-token",
            smart_session_client=True,
        )
        self.bodies: list[dict[str, Any]] = []
        self.create_task_calls = 0

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None):  # type: ignore[override]
        assert method == "POST" and path == "/vema/v1/work"
        assert body is not None
        self.bodies.append(dict(body))
        return {
            "ok": True,
            "action": "resume",
            "state": "running",
            "request_id": "req_voice_regression",
            "session_ref": "vs_de47becf13157911",
            "message": "enqueue:started",
            "data": {"session_ref": "vs_de47becf13157911", "thread_id": 1577302239108669471},
        }

    def create_task(self, payload):  # type: ignore[override]
        self.create_task_calls += 1
        return super().create_task(payload)


class VoicePathSmartSessionTests(unittest.TestCase):
    def test_answer_vema_query_uses_work_without_prefer(self) -> None:
        client = _RecordingHttp()
        with patch("context.router.sanitize_for_maestro", return_value=_ok_sanitize()):
            got = answer_vema_query(
                "ask Maestro for a read-only Helio-3 The Lab status check",
                vema_config=VemaConfig(
                    enabled=True, transport="http", smart_session_client=True
                ),
                maestro=client,  # type: ignore[arg-type]
            )
        self.assertTrue(got.ok)
        self.assertEqual(client.create_task_calls, 0)
        self.assertEqual(len(client.bodies), 1)
        body = client.bodies[0]
        self.assertEqual(body.get("kind"), "work")
        self.assertTrue(body.get("client_request_id"))
        hints = body.get("hints") or {}
        self.assertNotEqual(str(hints.get("prefer") or "").casefold(), "create")
        self.assertNotIn("prefer", hints)
        self.assertIn("Helio-3 The Lab", body.get("prompt") or "")
        self.assertIn("resume", got.text.lower())

    def test_force_create_still_uses_create_task(self) -> None:
        maestro = MagicMock()
        maestro.create_task.return_value = "force-1"
        maestro.work = MagicMock()
        with patch("context.router.sanitize_for_maestro", return_value=_ok_sanitize()):
            got = answer_vema_query(
                "ask Maestro to start a brand new persist session",
                vema_config=VemaConfig(enabled=True, smart_session_client=True),
                maestro=maestro,
                force_create=True,
            )
        self.assertTrue(got.ok)
        maestro.create_task.assert_called_once()
        maestro.work.assert_not_called()
        self.assertIn("force-1", got.text)

    def test_command_service_voice_path_does_not_create_task(self) -> None:
        from dataclasses import dataclass

        @dataclass
        class _FakeDecision:
            status: str
            intent: str | None
            model_score: float | None
            confidence: float | None
            reason: str
            decide_ms: float = 5.0
            server_eval_ms: float | None = 1.0
            raw: dict | None = None

        service = CommandService(load_config(ROOT / "config.toml"))
        self.assertTrue(
            bool((service.config.raw.get("vema") or {}).get("smart_session_client"))
        )
        client = _RecordingHttp()
        buf = TemporalBuffer(ContextConfig(enabled=True))
        service.config.raw.setdefault("vema", {})["enabled"] = True
        service.config.raw.setdefault("vema", {})["smart_session_client"] = True
        service.attach_context(
            buf,
            maestro_client=client,  # type: ignore[arg-type]
            vema_sanitize_client=MagicMock(),
        )
        handle = service.begin_request(execute_allowed=True)
        assert handle is not None
        decision = _FakeDecision(
            status="rejected",
            intent=None,
            model_score=0.1,
            confidence=0.1,
            reason="unknown",
        )
        with patch.object(service.client, "decide", return_value=decision):
            with patch(
                "context.router.sanitize_for_maestro",
                return_value=_ok_sanitize(),
            ):
                with patch("main.dispatch") as dispatch_mock:
                    outcome = service.process_text(
                        "dile a Maestro que haga un check read-only de Helio-3 The Lab",
                        handle,
                        execute_now=lambda: True,
                    )
        service.clear_active(handle)
        self.assertEqual(outcome.intent, VEMA_INTENT)
        self.assertEqual(outcome.state, "Completed")
        self.assertEqual(client.create_task_calls, 0)
        self.assertEqual(len(client.bodies), 1)
        self.assertNotIn("prefer", (client.bodies[0].get("hints") or {}))
        dispatch_mock.assert_not_called()


class StubWorkPathTests(unittest.TestCase):
    def test_stub_work_stores_without_prefer(self) -> None:
        stub = StubMaestroClient(config=VemaConfig(enabled=True))
        with patch("context.router.sanitize_for_maestro", return_value=_ok_sanitize()):
            got = answer_vema_query(
                "ask Maestro to review Redmine",
                vema_config=VemaConfig(enabled=True, smart_session_client=True),
                maestro=stub,
            )
        self.assertTrue(got.ok)
        stored = stub._tasks[got.task_id]["payload"]  # noqa: SLF001
        self.assertNotEqual(
            str((stored.get("hints") or {}).get("prefer") or "").casefold(),
            "create",
        )


if __name__ == "__main__":
    unittest.main()
