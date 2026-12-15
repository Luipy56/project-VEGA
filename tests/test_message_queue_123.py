"""VEGA 0.0.123: Message Queue correctness (deterministic fakes, not LLM counting)."""

from __future__ import annotations

import threading
import time
import unittest
from typing import Any

from context.message_queue import MessageQueue, QueueItem, wait_associated_speech
from listen.listening_gate import reset_listening_gate_for_tests


class FakeSpeechClock:
    """Deterministic speech: each turn plays for play_s unless canceled."""

    def __init__(self, play_s: float = 0.08) -> None:
        self.play_s = play_s
        self.lock = threading.Lock()
        self.completions: list[str] = []
        self.starts: list[str] = []
        self.cancelled: list[str] = []
        self.order: list[str] = []
        self.overlapping = False
        self._current: str | None = None

    def wait(self, item: QueueItem, cancel_event: threading.Event) -> str:
        with self.lock:
            if self._current is not None:
                self.overlapping = True
            self._current = item.request_id
            self.starts.append(item.request_id)
            self.order.append(item.text)
        deadline = time.time() + self.play_s
        while time.time() < deadline:
            if cancel_event.is_set():
                with self.lock:
                    self.cancelled.append(item.request_id)
                    self._current = None
                return "canceled"
            time.sleep(0.01)
        with self.lock:
            self.completions.append(item.request_id)
            self._current = None
        return "complete"


class MessageQueue123Tests(unittest.TestCase):
    def setUp(self) -> None:
        reset_listening_gate_for_tests()
        self.speech = FakeSpeechClock(play_s=0.08)
        self.started: list[str] = []
        self.block = threading.Event()
        self.block.set()
        self.entered = threading.Event()
        self.exec_flags: list[bool] = []
        self.mq = MessageQueue(
            turn_runner=self._runner,
            speech_waiter=self.speech.wait,
            cancel_hooks=lambda _i: None,
            max_pending=8,
        )

    def tearDown(self) -> None:
        self.block.set()
        self.mq.shutdown(timeout=2.0)
        reset_listening_gate_for_tests()

    def _runner(self, item: QueueItem) -> dict[str, Any]:
        self.entered.set()
        self.block.wait(timeout=2.0)
        self.started.append(item.request_id)
        self.exec_flags.append(bool(item.execute_allowed))
        return {
            "state": "Completed",
            "result_text": f"ok:{item.text}",
            "request_id": item.request_id,
        }

    def _wait_idle(self, timeout: float = 5.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            snap = self.mq.snapshot()
            if not snap["busy"] and snap["pending_count"] == 0 and not snap["has_work"]:
                return
            time.sleep(0.01)
        self.fail(f"not idle: {self.mq.snapshot()}")

    def test_a_identical_messages_five_audio_completions(self) -> None:
        """Test A: Say ping x5 while busy -> 5 IDs, 5 executions, 5 audio completions."""
        self.block.clear()
        ids = []
        first = self.mq.enqueue("Say ping", execute_allowed=False)
        self.assertTrue(first["ok"])
        ids.append(first["request_id"])
        self.assertTrue(self.entered.wait(1.0))
        for _ in range(4):
            r = self.mq.enqueue("Say ping", execute_allowed=False)
            self.assertTrue(r["ok"], r)
            self.assertFalse(r["started"])
            ids.append(r["request_id"])
        self.assertEqual(len(set(ids)), 5)
        self.assertEqual(self.mq.snapshot()["pending_count"], 4)
        # Snapshot must keep Remove rows stable (4 pending).
        snap = self.mq.snapshot()
        self.assertEqual(len(snap["pending"]), 4)
        self.assertTrue(snap["has_work"])
        self.block.set()
        self._wait_idle()
        self.assertEqual(self.started, ids)
        self.assertEqual(self.speech.completions, ids)
        self.assertFalse(self.speech.overlapping)
        self.assertEqual(self.speech.order, ["Say ping"] * 5)

    def test_b_fifo_playback_order(self) -> None:
        """Test B: alpha, bravo, charlie exact order."""
        ids = []
        for text in ("Say alpha", "Say bravo", "Say charlie"):
            r = self.mq.enqueue(text, execute_allowed=False)
            self.assertTrue(r["ok"])
            ids.append(r["request_id"])
        self._wait_idle()
        self.assertEqual(self.speech.order, ["Say alpha", "Say bravo", "Say charlie"])
        self.assertEqual(self.speech.completions, ids)

    def test_c_stop_next_advances_without_stale(self) -> None:
        """Test C: cancel active playback; next starts; no overlap."""
        self.speech.play_s = 1.0
        self.block.clear()
        a = self.mq.enqueue("Say one", execute_allowed=False)
        self.assertTrue(self.entered.wait(1.0))
        b = self.mq.enqueue("Say two", execute_allowed=False)
        self.assertTrue(b["ok"])
        self.block.set()
        # Wait until speech of first has started.
        deadline = time.time() + 2.0
        while time.time() < deadline and a["request_id"] not in self.speech.starts:
            time.sleep(0.01)
        self.assertIn(a["request_id"], self.speech.starts)
        self.mq.stop_next()
        self._wait_idle()
        self.assertIn(a["request_id"], self.speech.cancelled)
        self.assertIn(b["request_id"], self.speech.completions)
        self.assertNotIn(a["request_id"], self.speech.completions)
        self.assertFalse(self.speech.overlapping)

    def test_d_gui_snapshot_pending_stable(self) -> None:
        """Test D: pending rows + Remove targets reflect Python queue."""
        self.block.clear()
        self.mq.enqueue("active", execute_allowed=False)
        self.assertTrue(self.entered.wait(1.0))
        p1 = self.mq.enqueue("pending-1", execute_allowed=True)
        p2 = self.mq.enqueue("pending-2", execute_allowed=False)
        snap1 = self.mq.snapshot()
        self.assertEqual(snap1["pending_count"], 2)
        self.assertEqual(
            [p["request_id"] for p in snap1["pending"]],
            [p1["request_id"], p2["request_id"]],
        )
        # Remove only selected pending; active unchanged.
        rem = self.mq.cancel_pending(p1["request_id"])
        self.assertTrue(rem["ok"])
        snap2 = rem["snapshot"]
        self.assertEqual(snap2["pending_count"], 1)
        self.assertEqual(snap2["pending"][0]["request_id"], p2["request_id"])
        self.assertEqual(snap2["active"]["text"], "active")
        self.assertTrue(snap2["has_work"])
        # Second poll-equivalent snapshot stays consistent.
        snap3 = self.mq.snapshot()
        self.assertEqual(snap3["pending"][0]["request_id"], p2["request_id"])
        self.block.set()
        self._wait_idle()

    def test_handoff_never_idle_with_pending(self) -> None:
        seen_gap = False
        self.speech.play_s = 0.05
        for i in range(3):
            self.mq.enqueue(f"n{i}", execute_allowed=False)
        deadline = time.time() + 3.0
        while time.time() < deadline:
            snap = self.mq.snapshot()
            if snap["pending_count"] > 0 and not snap["busy"]:
                seen_gap = True
                break
            if not snap["has_work"]:
                break
            time.sleep(0.005)
        self._wait_idle()
        self.assertFalse(seen_gap)




if __name__ == "__main__":
    unittest.main()
