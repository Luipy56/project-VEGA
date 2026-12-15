"""VEGA 0.0.125: GUI must not show stale RESPONSE for a previous MQ turn.

Mirrors ui_assets/mq_gui_sync.js decision rules (keep in sync).
"""

from __future__ import annotations

import unittest
from pathlib import Path


def should_apply_mq_outcome(active_id, outcome_id, queue_has_work: bool) -> bool:
    active = None if active_id in (None, "") else str(active_id)
    outcome = None if outcome_id in (None, "") else str(outcome_id)
    if not outcome:
        return not queue_has_work
    if active and outcome != active:
        return False
    return True


def status_after_outcome(state, queue_has_work: bool, speaking: bool) -> tuple[str, str]:
    st = str(state or "").lower()
    if st in {"error", "cancelled", "canceled"}:
        return ("cancelled" if st == "canceled" else st, "Cancelled" if st == "canceled" else state)
    if queue_has_work or speaking:
        if speaking:
            return ("speaking", "Speaking")
        return ("processing", "Processing")
    return ("ready", "Ready")


def active_turn_transition(prev, nxt) -> tuple[bool, str | None]:
    prev_s = None if prev in (None, "") else str(prev)
    next_s = None if nxt in (None, "") else str(nxt)
    if next_s and next_s != prev_s:
        return True, next_s
    if not next_s and prev_s:
        return True, None
    return False, prev_s


class MqGuiSync125Tests(unittest.TestCase):
    def test_js_helper_file_exists(self) -> None:
        root = Path(__file__).resolve().parents[1]
        self.assertTrue((root / "ui_assets" / "mq_gui_sync.js").is_file())
        app = (root / "ui_assets" / "app.js").read_text(encoding="utf-8")
        self.assertIn("VegaMqGuiSync", app)
        self.assertIn("presentActiveMqTurn", app)
        self.assertIn("shouldApplyMqOutcome", app)
        html = (root / "ui_assets" / "index.html").read_text(encoding="utf-8")
        self.assertIn("mq_gui_sync.js", html)

    def test_alpha_outcome_applies_while_alpha_active(self) -> None:
        self.assertTrue(should_apply_mq_outcome("alpha", "alpha", True))

    def test_bravo_late_callback_cannot_overwrite_charlie(self) -> None:
        # Screenshot-2 defect: Charlie running, Bravo Completed must be ignored.
        self.assertFalse(should_apply_mq_outcome("charlie", "bravo", True))

    def test_bravo_applies_when_idle_after_complete(self) -> None:
        self.assertTrue(should_apply_mq_outcome(None, "bravo", False))

    def test_legacy_outcome_without_id_blocked_while_busy(self) -> None:
        self.assertFalse(should_apply_mq_outcome("charlie", None, True))
        self.assertTrue(should_apply_mq_outcome(None, None, False))

    def test_no_ready_while_queue_or_speaking(self) -> None:
        key, label = status_after_outcome("Completed", True, False)
        self.assertEqual((key, label), ("processing", "Processing"))
        key, label = status_after_outcome("Completed", False, True)
        self.assertEqual((key, label), ("speaking", "Speaking"))
        key, label = status_after_outcome("Completed", False, False)
        self.assertEqual((key, label), ("ready", "Ready"))

    def test_active_transition_alpha_to_bravo(self) -> None:
        changed, active = active_turn_transition("alpha", "bravo")
        self.assertTrue(changed)
        self.assertEqual(active, "bravo")

    def test_three_turn_delayed_callback_sequence(self) -> None:
        """Simulate Alpha -> Bravo -> Charlie with delayed UI callbacks."""
        active = None
        panel = None
        status = "ready"

        def dispatch(rid: str) -> None:
            nonlocal active, panel, status
            changed, new_active = active_turn_transition(active, rid)
            self.assertTrue(changed)
            active = new_active
            panel = f"processing:{rid}"
            status = "processing"

        def complete(rid: str, *, has_work: bool, speaking: bool) -> None:
            nonlocal panel, status, active
            if not should_apply_mq_outcome(active, rid, has_work):
                return
            panel = f"completed:{rid}"
            key, label = status_after_outcome("Completed", has_work, speaking)
            status = label

        dispatch("alpha")
        self.assertEqual(panel, "processing:alpha")
        complete("alpha", has_work=True, speaking=True)  # still speaking, next pending
        self.assertEqual(panel, "completed:alpha")
        self.assertEqual(status, "Speaking")

        dispatch("bravo")
        self.assertEqual(panel, "processing:bravo")
        # Late Alpha callback must not overwrite Bravo
        complete("alpha", has_work=True, speaking=False)
        self.assertEqual(panel, "processing:bravo")

        complete("bravo", has_work=True, speaking=False)
        self.assertEqual(panel, "completed:bravo")
        self.assertEqual(status, "Processing")

        dispatch("charlie")
        self.assertEqual(panel, "processing:charlie")
        # Late Bravo while Charlie active (screenshot-2)
        complete("bravo", has_work=True, speaking=False)
        self.assertEqual(panel, "processing:charlie")
        self.assertEqual(status.lower(), "processing")

        complete("charlie", has_work=False, speaking=False)
        self.assertEqual(panel, "completed:charlie")
        self.assertEqual(status, "Ready")


if __name__ == "__main__":
    unittest.main()
