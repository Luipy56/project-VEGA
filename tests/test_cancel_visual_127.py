"""VEGA 0.0.127: cancellation presentation + amber vs red semantics."""

from __future__ import annotations

import unittest
from pathlib import Path


def status_after_outcome(state, queue_has_work: bool, speaking: bool) -> tuple[str, str]:
    st = str(state or "").lower()
    if queue_has_work or speaking:
        if speaking:
            return ("speaking", "Speaking")
        return ("processing", "Processing")
    if st == "error":
        return ("error", "Error")
    if st in {"cancelled", "canceled"}:
        return ("cancelled", "Cancelled")
    return ("ready", "Ready")


def should_present_cancellation(active_id, canceled_id, queue_has_work: bool) -> bool:
    active = None if active_id in (None, "") else str(active_id)
    canceled = None if canceled_id in (None, "") else str(canceled_id)
    if queue_has_work and active and canceled and active != canceled:
        return False
    if active and canceled and active != canceled:
        return False
    return True


def tone_for_semantic(state: str) -> str:
    st = str(state or "").lower()
    if st in {"cancelled", "canceled", "cancelling", "cancel"}:
        return "cancel"
    if st in {"error", "failed", "timeout"}:
        return "err"
    if st in {"completed", "success", "ready", "ok"}:
        return "ok"
    if st in {
        "processing",
        "speaking",
        "thinking",
        "generating",
        "synthesizing",
        "active",
    }:
        return "active"
    if st in {"preview", "warn", "rejected"}:
        return "warn"
    return ""


class CancelVisual127Tests(unittest.TestCase):
    def test_assets_and_tokens(self) -> None:
        root = Path(__file__).resolve().parents[1]
        css = (root / "ui_assets" / "styles.css").read_text(encoding="utf-8")
        self.assertIn("--cancel:", css)
        self.assertIn("--active:", css)
        self.assertIn("--dot-cancel:", css)
        self.assertIn('data-tone="cancel"', css)
        # Cancelled must not share the err color rule with Failed.
        self.assertNotIn(
            'data-tone="cancelled"] {\n  color: var(--err);',
            css.replace("\r\n", "\n"),
        )
        app = (root / "ui_assets" / "app.js").read_text(encoding="utf-8")
        self.assertIn('mascot.flash("cancel", 600)', app)
        self.assertNotIn('setResponsePanel("failed", "Cancelled"', app)
        self.assertIn('dataset.tone = "cancel"', app)
        mascot = (root / "ui_assets" / "mascot.js").read_text(encoding="utf-8")
        self.assertIn('CANCELLED: "cancelled"', mascot)
        self.assertIn("AMBER", mascot)
        self.assertIn("flash", mascot)
        sync = (root / "ui_assets" / "mq_gui_sync.js").read_text(encoding="utf-8")
        self.assertIn("shouldPresentCancellation", sync)
        self.assertIn("toneForSemantic", sync)
        from version import version_tuple

        self.assertGreaterEqual(version_tuple(), (0, 0, 127))

    def test_cancel_status_yields_to_next_turn(self) -> None:
        key, label = status_after_outcome("Cancelled", True, False)
        self.assertEqual((key, label), ("processing", "Processing"))
        key, label = status_after_outcome("Cancelled", True, True)
        self.assertEqual((key, label), ("speaking", "Speaking"))
        key, label = status_after_outcome("Cancelled", False, False)
        self.assertEqual((key, label), ("cancelled", "Cancelled"))

    def test_error_stays_error_when_idle(self) -> None:
        key, label = status_after_outcome("Error", False, False)
        self.assertEqual((key, label), ("error", "Error"))
        # With follow-up work, prefer next-turn status (not sticky Error chrome).
        key, label = status_after_outcome("Error", True, False)
        self.assertEqual((key, label), ("processing", "Processing"))

    def test_stale_cancel_does_not_own_response(self) -> None:
        self.assertFalse(should_present_cancellation("bravo", "alpha", True))
        self.assertTrue(should_present_cancellation("alpha", "alpha", False))
        self.assertTrue(should_present_cancellation(None, "alpha", False))

    def test_tone_semantics_orange_vs_red_vs_cyan_vs_green(self) -> None:
        self.assertEqual(tone_for_semantic("Cancelled"), "cancel")
        self.assertEqual(tone_for_semantic("Failed"), "err")
        self.assertEqual(tone_for_semantic("Error"), "err")
        self.assertEqual(tone_for_semantic("Processing"), "active")
        self.assertEqual(tone_for_semantic("Speaking"), "active")
        self.assertEqual(tone_for_semantic("Ready"), "ok")
        self.assertEqual(tone_for_semantic("Completed"), "ok")

    def test_alpha_cancel_bravo_sequence(self) -> None:
        """Cancel Alpha while Bravo queued: Cancelled brief, then Bravo owns UI."""
        active = "alpha"
        panel = "processing:alpha"
        # User S/N on Alpha
        self.assertTrue(should_present_cancellation(active, "alpha", True))
        panel = "cancelled:alpha"
        # Bravo becomes active
        active = "bravo"
        self.assertFalse(should_present_cancellation(active, "alpha", True))
        panel = "processing:bravo"
        # Late Alpha cancel callback
        if should_present_cancellation(active, "alpha", True):
            panel = "cancelled:alpha"
        self.assertEqual(panel, "processing:bravo")
        key, label = status_after_outcome("Cancelled", True, True)
        self.assertEqual(label, "Speaking")

    def test_final_cancel_returns_idle_semantics(self) -> None:
        key, label = status_after_outcome("Cancelled", False, False)
        self.assertEqual((key, label), ("cancelled", "Cancelled"))
        # After feedback ends with empty queue → Ready
        key, label = status_after_outcome("Completed", False, False)
        self.assertEqual((key, label), ("ready", "Ready"))


if __name__ == "__main__":
    unittest.main()
