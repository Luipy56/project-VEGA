"""VEGA 0.0.122: Unified Message Queue deterministic scenarios."""

from __future__ import annotations

import threading
import time
import unittest
from typing import Any

from context.message_queue import MessageQueue, QueueItem
from listen.listening_gate import reset_listening_gate_for_tests


class FakeSpeech:
    """Controllable speech waiter stand-in (not real TTS)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.speaking = False
        self.completed_turns: list[str] = []
        self.cancelled: list[str] = []
        self._hold = threading.Event()
        self._hold.set()
        self.delay_s = 0.05

    def hold(self) -> None:
        self._hold.clear()

    def release(self) -> None:
        self._hold.set()

    def wait(self, item: QueueItem, cancel_event: threading.Event) -> str:
        with self.lock:
            self.speaking = True
        # Simulate playback; honor cancel.
        deadline = time.time() + 2.0
        while time.time() < deadline:
            if cancel_event.is_set():
                with self.lock:
                    self.speaking = False
                    self.cancelled.append(item.request_id)
                return "canceled"
            if not self._hold.is_set():
                time.sleep(0.01)
                continue
            time.sleep(self.delay_s)
            break
        with self.lock:
            self.speaking = False
            self.completed_turns.append(item.request_id)
        return "complete"


class MessageQueue122Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = reset_listening_gate_for_tests()
        self.gate.configure(protection_enabled=True, resume_delay_ms=0)
        self.speech = FakeSpeech()
        self.started: list[str] = []
        self.finished: list[str] = []
        self.contexts_seen: list[str] = []
        self.conversation = ["seed"]
        self.exec_flags: list[bool] = []
        self.fail_ids: set[str] = set()
        self.late_callbacks: list[str] = []
        self.block_turn = threading.Event()
        self.block_turn.set()
        self.turn_entered = threading.Event()
        self.mq = MessageQueue(
            turn_runner=self._runner,
            speech_waiter=self.speech.wait,
            cancel_hooks=self._cancel_hooks,
            max_pending=3,
            on_outcome=self._on_outcome,
        )

    def tearDown(self) -> None:
        self.block_turn.set()
        self.speech.release()
        self.mq.shutdown(timeout=2.0)
        reset_listening_gate_for_tests()

    def _runner(self, item: QueueItem) -> dict[str, Any]:
        self.turn_entered.set()
        self.block_turn.wait(timeout=2.0)
        self.started.append(item.request_id)
        self.contexts_seen.append("|".join(self.conversation))
        self.exec_flags.append(bool(item.execute_allowed))
        # Progressive ack belongs to the same turn (not a separate queue item).
        item.meta["ack"] = f"ack:{item.request_id}"
        if item.request_id in self.fail_ids:
            raise RuntimeError(f"boom:{item.text}")
        # Conversation advances when the turn executes (not at enqueue).
        self.conversation.append(item.text)
        return {
            "state": "Completed",
            "result_text": f"ok:{item.text}",
            "request_id": item.request_id,
            "ack": item.meta["ack"],
            "execute_allowed": bool(item.execute_allowed),
            "context": list(self.conversation),
        }

    def _cancel_hooks(self, item: QueueItem) -> None:
        self.late_callbacks.append(f"cancel:{item.request_id}")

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

    def _wait_pending(self, n: int, timeout: float = 2.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.mq.snapshot()["pending_count"] >= n:
                return
            time.sleep(0.01)
        self.fail(f"pending<{n}: {self.mq.snapshot()}")

    def test_01_run_while_idle_starts_immediately(self) -> None:
        r = self.mq.enqueue("one", execute_allowed=False)
        self.assertTrue(r["ok"])
        self.assertTrue(r["started"])
        self._wait_idle()
        self.assertEqual(self.started, [r["request_id"]])
        self.assertEqual(self.mq.last_outcome()["state"], "Completed")

    def test_02_run_during_thinking_enqueues(self) -> None:
        self.block_turn.clear()
        a = self.mq.enqueue("think", execute_allowed=False)
        self.assertTrue(self.turn_entered.wait(1.0))
        b = self.mq.enqueue("follow", execute_allowed=False)
        self.assertTrue(b["ok"])
        self.assertFalse(b["started"])
        snap = self.mq.snapshot()
        self.assertEqual(snap["pending_count"], 1)
        self.assertEqual(snap["active"]["text"], "think")
        self.block_turn.set()
        self._wait_idle()
        self.assertEqual(self.started, [a["request_id"], b["request_id"]])

    def test_03_run_during_speaking_enqueues(self) -> None:
        self.speech.hold()
        a = self.mq.enqueue("speak", execute_allowed=False)
        # Wait until runner finished and speech waiter is holding.
        deadline = time.time() + 2.0
        while time.time() < deadline and a["request_id"] not in self.started:
            time.sleep(0.01)
        deadline = time.time() + 2.0
        while time.time() < deadline and not self.speech.speaking:
            time.sleep(0.01)
        self.assertTrue(self.speech.speaking)
        b = self.mq.enqueue("nextq", execute_allowed=False)
        self.assertTrue(b["ok"])
        self.assertFalse(b["started"])
        self.assertEqual(self.mq.snapshot()["pending_count"], 1)
        self.speech.release()
        self._wait_idle()
        self.assertEqual(self.started, [a["request_id"], b["request_id"]])

    def test_04_three_requests_fifo(self) -> None:
        ids = []
        for text in ("a", "b", "c"):
            r = self.mq.enqueue(text, execute_allowed=False)
            ids.append(r["request_id"])
        self._wait_idle()
        self.assertEqual(self.started, ids)
        self.assertEqual(self.finished, ids)
        self.assertEqual(self.mq.last_outcome()["result_text"], "ok:c")

    def test_05_stop_next_cancels_and_runs_next(self) -> None:
        self.block_turn.clear()
        a = self.mq.enqueue("cur", execute_allowed=False)
        self.assertTrue(self.turn_entered.wait(1.0))
        b = self.mq.enqueue("nxt", execute_allowed=False)
        self.assertEqual(self.mq.snapshot()["pending_count"], 1)
        self.mq.stop_next()
        self.block_turn.set()
        self._wait_idle()
        # First canceled before/during run; second should execute.
        self.assertIn(b["request_id"], self.started)
        last = self.mq.last_outcome()
        self.assertEqual(last["mq_request_id"], b["request_id"])
        self.assertNotEqual(last.get("mq_status"), "canceled")

    def test_06_stop_next_empty_returns_idle(self) -> None:
        self.block_turn.clear()
        self.mq.enqueue("only", execute_allowed=False)
        self.assertTrue(self.turn_entered.wait(1.0))
        self.mq.stop_next()
        self.block_turn.set()
        self._wait_idle()
        snap = self.mq.snapshot()
        self.assertFalse(snap["busy"])
        self.assertEqual(snap["pending_count"], 0)

    def test_07_cancel_pending_keeps_active(self) -> None:
        self.block_turn.clear()
        a = self.mq.enqueue("active", execute_allowed=False)
        self.assertTrue(self.turn_entered.wait(1.0))
        b = self.mq.enqueue("pending", execute_allowed=False)
        rem = self.mq.cancel_pending(b["request_id"])
        self.assertTrue(rem["ok"])
        self.assertEqual(self.mq.snapshot()["pending_count"], 0)
        self.assertEqual(self.mq.snapshot()["active"]["request_id"], a["request_id"])
        self.block_turn.set()
        self._wait_idle()
        self.assertEqual(self.started, [a["request_id"]])

    def test_08_failed_request_does_not_poison_queue(self) -> None:
        first = self.mq.enqueue("bad", execute_allowed=False)
        self.fail_ids.add(first["request_id"])
        second = self.mq.enqueue("good", execute_allowed=False)
        self._wait_idle()
        self.assertEqual(self.started, [first["request_id"], second["request_id"]])
        self.assertEqual(self.mq.last_outcome()["state"], "Completed")
        self.assertIn("ok:good", self.mq.last_outcome()["result_text"])

    def test_09_followup_sees_updated_context(self) -> None:
        self.mq.enqueue("first", execute_allowed=False)
        self.mq.enqueue("second", execute_allowed=False)
        self._wait_idle()
        self.assertEqual(self.contexts_seen[0], "seed")
        self.assertEqual(self.contexts_seen[1], "seed|first")

    def test_10_late_callback_cannot_resurrect_canceled(self) -> None:
        self.block_turn.clear()
        a = self.mq.enqueue("late", execute_allowed=False)
        self.assertTrue(self.turn_entered.wait(1.0))
        epoch_before = self.mq.snapshot()["epoch"]
        self.mq.stop_next()
        self.assertGreater(self.mq.snapshot()["epoch"], epoch_before)
        # Stale publish attempt: worker should not leave active stuck.
        self.block_turn.set()
        self._wait_idle()
        snap = self.mq.snapshot()
        self.assertIsNone(snap["active"])
        # Canceled turn must not be the surviving completed outcome if nothing else ran.
        last = self.mq.last_outcome()
        if last and last.get("mq_request_id") == a["request_id"]:
            self.assertEqual(last.get("mq_status"), "canceled")

    def test_11_rapid_stop_next_no_duplicate_active(self) -> None:
        self.speech.delay_s = 0.02
        ids = []
        for i in range(3):
            r = self.mq.enqueue(f"r{i}", execute_allowed=False)
            self.assertTrue(r["ok"], r)
            ids.append(r["request_id"])
        for _ in range(5):
            self.mq.stop_next()
            time.sleep(0.01)
        self._wait_idle()
        self.assertEqual(len(self.started), len(set(self.started)))
        self.assertLessEqual(len(self.started), 3)
        # Never two overlapping actives in finished timeline.
        self.assertLessEqual(len(self.finished), 3)

    def test_12_preview_execute_frozen_at_enqueue(self) -> None:
        self.block_turn.clear()
        a = self.mq.enqueue("toolish", execute_allowed=False)
        self.assertTrue(self.turn_entered.wait(1.0))
        # Live preference flip must not promote queued/running Preview item.
        b = self.mq.enqueue("later", execute_allowed=True)
        self.block_turn.set()
        self._wait_idle()
        self.assertEqual(self.exec_flags[0], False)
        self.assertEqual(self.exec_flags[1], True)
        self.assertFalse(bool(a.get("execute_allowed")))
        self.assertTrue(bool(b.get("execute_allowed")))
        self.assertFalse(self.mq.snapshot()["busy"])

    def test_13_progressive_ack_same_turn(self) -> None:
        r = self.mq.enqueue("hello", execute_allowed=False)
        self._wait_idle()
        out = self.mq.last_outcome()
        self.assertEqual(out["ack"], f"ack:{r['request_id']}")
        # Only one queue item was processed.
        self.assertEqual(len(self.finished), 1)

    def test_14_listening_gate_recovery(self) -> None:
        self.gate.activate(reason="tts", conversation_id="c1")
        self.gate.note_recognition_session(3)
        self.gate.end_turn(reason="ok")
        deadline = time.time() + 1.0
        while self.gate.is_suppressing() and time.time() < deadline:
            time.sleep(0.01)
        self.assertFalse(self.gate.is_suppressing())
        self.mq.enqueue("after-gate", execute_allowed=False)
        self._wait_idle()
        self.gate.clear_session_contamination(reason="listener_enable")
        self.assertFalse(self.gate.should_drop_transcription(session_id=99))

    def test_15_queue_snapshot_for_gui(self) -> None:
        self.block_turn.clear()
        self.mq.enqueue("run", execute_allowed=False)
        self.assertTrue(self.turn_entered.wait(1.0))
        self.mq.enqueue("p1", execute_allowed=True)
        self.mq.enqueue("p2", execute_allowed=False)
        snap = self.mq.snapshot()
        self.assertIsNotNone(snap["active"])
        self.assertEqual(snap["pending_count"], 2)
        self.assertEqual(snap["pending"][0]["text"], "p1")
        self.assertTrue(snap["pending"][0]["execute_allowed"])
        self.assertFalse(snap["pending"][1]["execute_allowed"])
        self.block_turn.set()
        self._wait_idle()

    def test_16_bounded_queue_rejects_visibly(self) -> None:
        self.block_turn.clear()
        self.mq.enqueue("a", execute_allowed=False)
        self.assertTrue(self.turn_entered.wait(1.0))
        self.assertTrue(self.mq.enqueue("b", execute_allowed=False)["ok"])
        self.assertTrue(self.mq.enqueue("c", execute_allowed=False)["ok"])
        self.assertTrue(self.mq.enqueue("d", execute_allowed=False)["ok"])
        rejected = self.mq.enqueue("e", execute_allowed=False)
        self.assertFalse(rejected["ok"])
        self.assertEqual(rejected["code"], "queue_full")
        self.assertIn("full", rejected["error"].lower())
        self.block_turn.set()
        self._wait_idle()


if __name__ == "__main__":
    unittest.main()
