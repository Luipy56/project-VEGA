"""Offline tests for VEGA Response panel classification + stale-guard."""

from __future__ import annotations

import unittest

from context.router import CONTEXT_INTENT, VEMA_INTENT
from response_panel import (
    PHASE_COMPLETED,
    PHASE_FAILED,
    PHASE_IDLE,
    PHASE_TIMEOUT,
    SOURCE_MAESTRO,
    SOURCE_NONE,
    SOURCE_QWEN,
    SOURCE_TOOL,
    apply_if_current,
    build_response_panel,
    classify_source,
    is_timeout_reason,
    normalize_answer_text,
)


class ClassifySourceTests(unittest.TestCase):
    def test_context_is_qwen(self) -> None:
        self.assertEqual(classify_source(CONTEXT_INTENT), SOURCE_QWEN)

    def test_vema_is_maestro_not_executed(self) -> None:
        view = build_response_panel(
            state="Completed",
            intent=VEMA_INTENT,
            result_text="Queued Maestro task stub-1: Review notes",
            executed=False,
        )
        self.assertEqual(view.source, SOURCE_MAESTRO)
        self.assertIn("queued", view.label.casefold())
        self.assertNotIn("executed", view.label.casefold())

    def test_tool_intent(self) -> None:
        self.assertEqual(classify_source("chrome_open", executed=True), SOURCE_TOOL)

    def test_reject_label_is_none(self) -> None:
        self.assertEqual(classify_source("unknown"), SOURCE_NONE)


class BuildPanelTests(unittest.TestCase):
    def test_qwen_completed(self) -> None:
        view = build_response_panel(
            state="Completed",
            intent=CONTEXT_INTENT,
            result_text="You were talking about Phase 2.",
        )
        self.assertEqual(view.phase, PHASE_COMPLETED)
        self.assertEqual(view.source, SOURCE_QWEN)
        self.assertTrue(view.show_answer)
        self.assertIn("Phase 2", view.text)

    def test_qwen_empty_is_failed(self) -> None:
        view = build_response_panel(
            state="Completed",
            intent=CONTEXT_INTENT,
            result_text="   ",
        )
        self.assertEqual(view.phase, PHASE_FAILED)
        self.assertIn("Empty", view.text)

    def test_qwen_timeout(self) -> None:
        view = build_response_panel(
            state="Rejected",
            intent=CONTEXT_INTENT,
            result_text="timed out after 60s",
        )
        self.assertEqual(view.phase, PHASE_TIMEOUT)

    def test_qwen_failed(self) -> None:
        view = build_response_panel(
            state="Rejected",
            intent=CONTEXT_INTENT,
            result_text="Ollama unreachable",
        )
        self.assertEqual(view.phase, PHASE_FAILED)
        self.assertIn("unreachable", view.text.casefold())

    def test_tool_stays_idle_panel(self) -> None:
        view = build_response_panel(
            state="Completed",
            intent="volume_up",
            result_text="ok: volume raised",
            executed=True,
        )
        self.assertEqual(view.phase, PHASE_IDLE)
        self.assertEqual(view.source, SOURCE_TOOL)
        self.assertFalse(view.show_answer)
        self.assertEqual(view.text, "")

    def test_unicode_preserved(self) -> None:
        text = "Estabas hablando sobre café ☕ y el plan mañana"
        view = build_response_panel(
            state="Completed",
            intent=CONTEXT_INTENT,
            result_text=text,
        )
        self.assertEqual(view.text, text)

    def test_long_text_kept(self) -> None:
        long = ("palabra " * 400).strip()
        view = build_response_panel(
            state="Completed",
            intent=CONTEXT_INTENT,
            result_text=long,
        )
        self.assertEqual(view.text, long)
        self.assertGreater(len(view.text), 2000)


class StaleGuardTests(unittest.TestCase):
    def test_apply_if_current_accepts_match(self) -> None:
        panel = build_response_panel(
            state="Completed",
            intent=CONTEXT_INTENT,
            result_text="ok",
        )
        self.assertIs(apply_if_current(3, 3, panel), panel)

    def test_apply_if_current_rejects_stale(self) -> None:
        panel = build_response_panel(
            state="Completed",
            intent=CONTEXT_INTENT,
            result_text="old",
        )
        self.assertIsNone(apply_if_current(5, 4, panel))


class HelpersTests(unittest.TestCase):
    def test_timeout_markers(self) -> None:
        self.assertTrue(is_timeout_reason("URLError: timed out"))
        self.assertTrue(is_timeout_reason("Timeout"))
        self.assertFalse(is_timeout_reason("connection refused"))

    def test_normalize(self) -> None:
        self.assertEqual(normalize_answer_text("  hi\n"), "hi")
        self.assertEqual(normalize_answer_text(None), "")


if __name__ == "__main__":
    unittest.main()
