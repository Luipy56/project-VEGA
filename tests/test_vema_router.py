"""Unit tests for VEMA wake-router allowlist + stub handoff (FEAT 2104)."""

from __future__ import annotations

import sys
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.buffer import ContextConfig, TemporalBuffer  # noqa: E402
from context.maestro_client import StubMaestroClient, VemaConfig  # noqa: E402
from context.router import (  # noqa: E402
    REASON_VEMA_DISABLED,
    VEMA_INTENT,
    answer_vema_query,
    is_context_query,
    is_vema_query,
)
from context.vema_sanitize import VemaSanitizeResult  # noqa: E402
from main import CommandService, load_config  # noqa: E402


def _ok_sanitize(
    title: str = "Review Redmine",
    prompt: str = "Review Redmine issue and summarize blockers.",
) -> VemaSanitizeResult:
    return VemaSanitizeResult(
        ok=True,
        title=title,
        prompt=prompt,
        reason="ok",
        model="test",
        elapsed_ms=8.0,
    )


@dataclass
class _FakeDecision:
    status: str
    intent: str | None
    model_score: float | None
    confidence: float | None
    reason: str
    decide_ms: float = 5.0
    server_eval_ms: float | None = 1.0
    raw: dict[str, Any] | None = None


class VemaAllowlistTests(unittest.TestCase):
    def test_en_es_maestro_phrases(self) -> None:
        self.assertTrue(is_vema_query("ask Maestro to review Redmine"))
        self.assertTrue(is_vema_query("VEGA, tell Maestro to check the logs"))
        self.assertTrue(is_vema_query("dile a Maestro que revise Redmine"))
        self.assertTrue(is_vema_query("Dile al Maestro que revise Redmine"))
        self.assertTrue(is_vema_query("delega a Maestro la revisión"))
        self.assertTrue(is_vema_query("pídele a Maestro que revise"))

    def test_tools_and_context_not_vema(self) -> None:
        self.assertFalse(is_vema_query("abre Chrome"))
        self.assertFalse(is_vema_query("open Chrome"))
        self.assertFalse(is_vema_query("volume up"))
        self.assertFalse(is_vema_query("what was I saying"))
        self.assertFalse(is_vema_query("qué estaba diciendo"))
        self.assertFalse(is_vema_query(""))
        self.assertFalse(is_vema_query("maestro"))  # bare name, no cue

    def test_context_and_vema_disjoint(self) -> None:
        self.assertTrue(is_context_query("what was I saying"))
        self.assertFalse(is_vema_query("what was I saying"))
        self.assertTrue(is_vema_query("ask Maestro to note this"))
        self.assertFalse(is_context_query("ask Maestro to note this"))


class AnswerVemaQueryTests(unittest.TestCase):
    def test_disabled_clear_refusal(self) -> None:
        maestro = MagicMock()
        with patch(
            "context.router.sanitize_for_maestro",
            return_value=_ok_sanitize(),
        ) as sanitize:
            got = answer_vema_query(
                "dile a Maestro que revise Redmine",
                vema_config=VemaConfig(enabled=False),
                maestro=maestro,
            )
        self.assertTrue(got.matched)
        self.assertFalse(got.ok)
        self.assertEqual(got.reason, REASON_VEMA_DISABLED)
        sanitize.assert_not_called()
        maestro.create_task.assert_not_called()

    def test_stub_handoff_returns_task_id(self) -> None:
        maestro = StubMaestroClient(config=VemaConfig(enabled=True, dry_run=False))
        with patch(
            "context.router.sanitize_for_maestro",
            return_value=_ok_sanitize(),
        ) as sanitize:
            got = answer_vema_query(
                "ask Maestro to review Redmine",
                vema_config=VemaConfig(enabled=True),
                maestro=maestro,
                sanitize_client=MagicMock(),
            )
        self.assertTrue(got.ok)
        self.assertTrue(got.matched)
        self.assertTrue(bool(got.task_id))
        # Semantic path: user-facing ack from work resolution (not legacy Queued text).
        self.assertTrue("Maestro" in got.text or got.task_id in got.text)
        self.assertFalse(got.dry_run)
        sanitize.assert_called_once()
        status = maestro.get_status(got.task_id)
        self.assertTrue(status["ok"])
        stored = maestro._tasks[got.task_id]["payload"]  # noqa: SLF001
        self.assertEqual(stored["prompt"], "Review Redmine issue and summarize blockers.")
        self.assertFalse(stored["dry_run"])
        self.assertNotEqual(
            str((stored.get("hints") or {}).get("prefer") or "").casefold(),
            "create",
        )

    def test_dry_run_flag_in_payload_and_ui(self) -> None:
        maestro = StubMaestroClient(config=VemaConfig(enabled=True, dry_run=True))
        with patch(
            "context.router.sanitize_for_maestro",
            return_value=_ok_sanitize(title="Note Phase 2C"),
        ):
            got = answer_vema_query(
                "tell Maestro to note Phase 2C",
                vema_config=VemaConfig(enabled=True, dry_run=True),
                maestro=maestro,
            )
        self.assertTrue(got.ok)
        self.assertTrue(got.dry_run)
        payload = maestro._tasks[got.task_id]["payload"]  # noqa: SLF001
        self.assertTrue(payload["dry_run"])
        self.assertNotEqual(
            str((payload.get("hints") or {}).get("prefer") or "").casefold(),
            "create",
        )

    def test_optional_buffer_excerpt_passed_to_sanitize(self) -> None:
        buf = TemporalBuffer(ContextConfig(enabled=True, hard_gap_seconds=120.0))
        buf.append("talking about Redmine blockers", engine="test")
        maestro = StubMaestroClient(config=VemaConfig(enabled=True))
        with patch(
            "context.router.sanitize_for_maestro",
            return_value=_ok_sanitize(),
        ) as sanitize:
            got = answer_vema_query(
                "ask Maestro to review Redmine",
                vema_config=VemaConfig(enabled=True),
                maestro=maestro,
                buffer=buf,
            )
        self.assertTrue(got.ok)
        kwargs = sanitize.call_args.kwargs
        excerpt = kwargs.get("context_excerpt")
        self.assertIsNotNone(excerpt)
        self.assertIn("Redmine blockers", excerpt or "")

    def test_non_allowlist_not_matched(self) -> None:
        maestro = MagicMock()
        with patch("context.router.sanitize_for_maestro") as sanitize:
            got = answer_vema_query(
                "abre Chrome",
                vema_config=VemaConfig(enabled=True),
                maestro=maestro,
            )
        self.assertFalse(got.matched)
        sanitize.assert_not_called()
        maestro.create_task.assert_not_called()

    def test_sanitize_failure_refused(self) -> None:
        maestro = MagicMock()
        with patch(
            "context.router.sanitize_for_maestro",
            return_value=VemaSanitizeResult(
                ok=False,
                title="",
                prompt="",
                reason="ollama down",
                model="test",
            ),
        ):
            got = answer_vema_query(
                "ask Maestro to review",
                vema_config=VemaConfig(enabled=True),
                maestro=maestro,
            )
        self.assertTrue(got.matched)
        self.assertFalse(got.ok)
        self.assertIn("ollama down", got.reason)
        maestro.create_task.assert_not_called()


class CommandServiceVemaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = CommandService(load_config(ROOT / "config.toml"))
        # config.toml defaults [vema] enabled=false; override via attach + patch
        self.maestro = StubMaestroClient(config=VemaConfig(enabled=True))

    def test_tool_first_chrome_unchanged(self) -> None:
        buf = TemporalBuffer(ContextConfig(enabled=True))
        sanitize_client = MagicMock()
        self.service.attach_context(
            buf,
            maestro_client=self.maestro,
            vema_sanitize_client=sanitize_client,
        )
        # Force enabled for this service instance
        self.service.config.raw.setdefault("vema", {})["enabled"] = True

        handle = self.service.begin_request(execute_allowed=False)
        assert handle is not None
        decision = _FakeDecision(
            status="accepted",
            intent="chrome_open",
            model_score=0.9,
            confidence=0.9,
            reason="ok",
        )
        with patch.object(self.service.client, "decide", return_value=decision):
            with patch("context.router.sanitize_for_maestro") as sanitize:
                outcome = self.service.process_text(
                    "abre Chrome", handle, execute_now=lambda: False
                )
        self.service.clear_active(handle)
        self.assertEqual(outcome.intent, "chrome_open")
        self.assertEqual(outcome.state, "Preview")
        sanitize.assert_not_called()

    def test_vema_path_when_laya_rejects(self) -> None:
        buf = TemporalBuffer(ContextConfig(enabled=True))
        self.service.config.raw.setdefault("vema", {})["enabled"] = True
        self.service.attach_context(
            buf,
            maestro_client=self.maestro,
            vema_sanitize_client=MagicMock(),
        )
        handle = self.service.begin_request(execute_allowed=True)
        assert handle is not None
        decision = _FakeDecision(
            status="rejected",
            intent=None,
            model_score=0.1,
            confidence=0.1,
            reason="unknown",
        )
        with patch.object(self.service.client, "decide", return_value=decision):
            with patch(
                "context.router.sanitize_for_maestro",
                return_value=_ok_sanitize(),
            ):
                with patch("main.dispatch") as dispatch_mock:
                    outcome = self.service.process_text(
                        "dile a Maestro que revise Redmine",
                        handle,
                        execute_now=lambda: True,
                    )
        self.service.clear_active(handle)
        self.assertEqual(outcome.state, "Completed")
        self.assertEqual(outcome.intent, VEMA_INTENT)
        self.assertFalse(outcome.executed)
        self.assertTrue(bool(outcome.result_text))
        self.assertIn("Maestro", outcome.result_text)
        dispatch_mock.assert_not_called()

    def test_vema_refused_when_disabled(self) -> None:
        # Explicitly disable VEMA for this refusal path.
        self.service.config.raw.setdefault("vema", {})["enabled"] = False
        self.service.attach_context(
            TemporalBuffer(ContextConfig(enabled=True)),
            maestro_client=self.maestro,
            vema_sanitize_client=MagicMock(),
        )
        handle = self.service.begin_request(execute_allowed=False)
        assert handle is not None
        decision = _FakeDecision(
            status="rejected",
            intent=None,
            model_score=0.0,
            confidence=0.0,
            reason="unknown",
        )
        with patch.object(self.service.client, "decide", return_value=decision):
            with patch("context.router.sanitize_for_maestro") as sanitize:
                outcome = self.service.process_text(
                    "ask Maestro to review Redmine",
                    handle,
                    execute_now=lambda: False,
                )
        self.service.clear_active(handle)
        self.assertEqual(outcome.state, "Rejected")
        self.assertEqual(outcome.intent, VEMA_INTENT)
        self.assertEqual(outcome.result_text, REASON_VEMA_DISABLED)
        sanitize.assert_not_called()


if __name__ == "__main__":
    unittest.main()
