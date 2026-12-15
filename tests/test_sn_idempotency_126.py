"""VEGA 0.0.126: S/N targets active id; repeat cancel is idempotent."""

from __future__ import annotations

import threading
import time
import unittest
from pathlib import Path
from typing import Any

from context.message_queue import MessageQueue, QueueItem
from listen.listening_gate import reset_listening_gate_for_tests


def should_clear_sn_pending(
    sn_in_flight: bool, sn_pending_target_id, active_mq_request_id
) -> bool:
    if not sn_in_flight:
        return False
    pending = (
        None
        if sn_pending_target_id in (None, "")
        else str(sn_pending_target_id)
    )
    active = (
        None
        if active_mq_request_id in (None, "")
        else str(active_mq_request_id)
    )
    if pending is None:
        return True
    return active != pending


def sn_control_state(sn_in_flight: bool, can_stop_next: bool) -> dict[str, Any]:
    if sn_in_flight:
        return {"disabled": True, "hidden": False, "label": "Stopping..."}
    return {
        "disabled": not can_stop_next,
        "hidden": not can_stop_next,
        "label": "S/N",
    }


class FakeSpeech:
    def __init__(self) -> None:
        self.cancelled: list[str] = []
        self.delay_s = 0.01

    def wait(self, item: QueueItem, cancel_event: threading.Event) -> str:
        deadline = time.time() + 2.0
        while time.time() < deadline:
            if cancel_event.is_set():
                self.cancelled.append(item.request_id)
                return "canceled"
            time.sleep(self.delay_s)
            return "complete"
        return "complete"


class SnIdempotency126Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = reset_listening_gate_for_tests()
        self.gate.configure(protection_enabled=True, resume_delay_ms=0)
        self.speech = FakeSpeech()
        self.started: list[str] = []
        self.finished: list[str] = []
        self.hooks_canceled: list[str] = []
        self.block_turn = threading.Event()
        self.block_turn.set()
        self.turn_entered = threading.Event()
        self.mq = MessageQueue(
            turn_runner=self._runner,
            speech_waiter=self.speech.wait,
            cancel_hooks=self._cancel_hooks,
            max_pending=8,
            on_outcome=self._on_outcome,
        )

    def tearDown(self) -> None:
        self.block_turn.set()
        self.mq.shutdown(timeout=2.0)
        reset_listening_gate_for_tests()

    def _runner(self, item: QueueItem) -> dict[str, Any]:
        self.turn_entered.set()
        self.block_turn.wait(timeout=2.0)
        self.started.append(item.request_id)
        return {
            "state": "Completed",
            "result_text": f"ok:{item.text}",
            "request_id": item.request_id,
        }

    def _cancel_hooks(self, item: QueueItem) -> None:
        self.hooks_canceled.append(item.request_id)

    def _on_outcome(self, item: QueueItem, payload: dict[str, Any]) -> None:
        self.finished.append(item.request_id)

    def _wait_idle(self, timeout: float = 2.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            snap = self.mq.snapshot()
            if not snap["busy"] and snap["pending_count"] == 0:
                return
            time.sleep(0.01)
        self.fail(f"queue not idle: {self.mq.snapshot()}")

    def test_assets_renamed_to_sn(self) -> None:
        root = Path(__file__).resolve().parents[1]
        html = (root / "ui_assets" / "index.html").read_text(encoding="utf-8")
        self.assertIn(">S/N</button>", html)
        self.assertNotIn(">STOP/NEXT</button>", html)
        app = (root / "ui_assets" / "app.js").read_text(encoding="utf-8")
        self.assertIn("Stopping...", app)
        self.assertIn("snInFlight", app)
        self.assertIn("snPendingTargetId", app)
        sync = (root / "ui_assets" / "mq_gui_sync.js").read_text(encoding="utf-8")
        self.assertIn("shouldClearSnPending", sync)
        self.assertIn("snControlState", sync)
        from version import __version__

        self.assertGreaterEqual(tuple(int(x) for x in __version__.split(".")), (0, 0, 126))

    def test_gui_sn_pending_rules(self) -> None:
        self.assertFalse(should_clear_sn_pending(False, "bravo", "bravo"))
        self.assertFalse(should_clear_sn_pending(True, "bravo", "bravo"))
        self.assertTrue(should_clear_sn_pending(True, "bravo", "charlie"))
        self.assertTrue(should_clear_sn_pending(True, "bravo", None))
        st = sn_control_state(True, True)
        self.assertEqual(st["label"], "Stopping...")
        self.assertTrue(st["disabled"])
        st2 = sn_control_state(False, True)
        self.assertEqual(st2["label"], "S/N")
        self.assertFalse(st2["disabled"])

    def test_stop_next_targets_active_id(self) -> None:
        self.block_turn.clear()
        self.turn_entered.clear()
        a = self.mq.enqueue("bravo", execute_allowed=False)
        self.assertTrue(self.turn_entered.wait(1.0))
        b = self.mq.enqueue("charlie", execute_allowed=False)
        click_ms = time.time() * 1000.0
        res = self.mq.stop_next(
            target_request_id=a["request_id"], client_click_ms=click_ms
        )
        self.assertEqual(res["action"], "stop_next")
        self.assertEqual(res["canceled_request_id"], a["request_id"])
        self.assertIsNotNone(res["handler_entry_ms"])
        self.assertIsNotNone(res["cancel_applied_ms"])
        self.assertGreaterEqual(res["handler_entry_ms"], click_ms - 1.0)
        self.turn_entered.clear()
        self.block_turn.set()
        self.assertTrue(self.turn_entered.wait(1.0))
        self.assertEqual(self.mq.snapshot()["active"]["request_id"], b["request_id"])
        self.block_turn.set()
        self._wait_idle()
        self.assertIn(b["request_id"], self.started)
        self.assertNotIn(b["request_id"], self.hooks_canceled)

    def test_repeat_stop_same_id_is_idempotent(self) -> None:
        """Reproduce 1db895e4e975: second S/N for Bravo must not cancel Charlie."""
        self.block_turn.clear()
        self.turn_entered.clear()
        bravo = self.mq.enqueue("Bravo", execute_allowed=False)
        self.assertTrue(self.turn_entered.wait(1.0))
        charlie = self.mq.enqueue("Charlie", execute_allowed=False)
        first = self.mq.stop_next(target_request_id=bravo["request_id"])
        self.assertEqual(first["action"], "stop_next")
        self.assertEqual(first["canceled_request_id"], bravo["request_id"])
        self.turn_entered.clear()
        self.block_turn.set()
        self.assertTrue(self.turn_entered.wait(1.0))
        self.assertEqual(
            self.mq.snapshot()["active"]["request_id"], charlie["request_id"]
        )
        hooks_before = list(self.hooks_canceled)
        second = self.mq.stop_next(target_request_id=bravo["request_id"])
        self.assertEqual(second["action"], "idempotent_noop")
        self.assertEqual(second["reason"], "target_not_active")
        self.assertIsNone(second["canceled_request_id"])
        self.assertEqual(self.hooks_canceled, hooks_before)
        self.assertEqual(
            self.mq.snapshot()["active"]["request_id"], charlie["request_id"]
        )
        self.block_turn.set()
        self._wait_idle()
        last = self.mq.last_outcome()
        self.assertEqual(last["mq_request_id"], charlie["request_id"])
        self.assertNotEqual(last.get("mq_status"), "canceled")

    def test_deliberate_cancel_of_next_once_active(self) -> None:
        self.block_turn.clear()
        self.turn_entered.clear()
        a = self.mq.enqueue("A", execute_allowed=False)
        self.assertTrue(self.turn_entered.wait(1.0))
        b = self.mq.enqueue("B", execute_allowed=False)
        self.mq.stop_next(target_request_id=a["request_id"])
        self.turn_entered.clear()
        self.block_turn.set()
        self.assertTrue(self.turn_entered.wait(1.0))
        self.block_turn.clear()
        res = self.mq.stop_next(target_request_id=b["request_id"])
        self.assertEqual(res["action"], "stop_next")
        self.assertEqual(res["canceled_request_id"], b["request_id"])
        self.block_turn.set()
        self._wait_idle()

    def test_untargeted_stop_still_cancels_active(self) -> None:
        self.block_turn.clear()
        self.turn_entered.clear()
        a = self.mq.enqueue("only", execute_allowed=False)
        self.assertTrue(self.turn_entered.wait(1.0))
        res = self.mq.stop_next()
        self.assertEqual(res["action"], "stop_next")
        self.assertEqual(res["canceled_request_id"], a["request_id"])
        self.block_turn.set()
        self._wait_idle()

    def test_click_to_cancel_latency_instrumented(self) -> None:
        self.block_turn.clear()
        self.turn_entered.clear()
        a = self.mq.enqueue("lat", execute_allowed=False)
        self.assertTrue(self.turn_entered.wait(1.0))
        click_ms = time.time() * 1000.0
        time.sleep(0.005)
        res = self.mq.stop_next(
            target_request_id=a["request_id"], client_click_ms=click_ms
        )
        self.assertIsNotNone(res["handler_entry_ms"])
        self.assertIsNotNone(res["cancel_applied_ms"])
        self.assertGreaterEqual(res["handler_entry_ms"] - click_ms, 0.0)
        self.assertGreaterEqual(
            res["cancel_applied_ms"] - res["handler_entry_ms"], 0.0
        )
        # Local MQ cancel path should stay well under 50ms once in Python.
        self.assertLess(res["cancel_applied_ms"] - res["handler_entry_ms"], 50.0)
        self.block_turn.set()
        self._wait_idle()


if __name__ == "__main__":
    unittest.main()
