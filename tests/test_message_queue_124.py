"""VEGA 0.0.124: MQ must wait for playback drain Future (not tts_enabled bare skip)."""

from __future__ import annotations

import threading
import time
import unittest
from typing import Any

from context.message_queue import MessageQueue, QueueItem, wait_associated_speech
from context.tts_local import SpeechItem, get_speech_queue, reset_tts, tts_enabled


class SlowSpeechBackend:
    """Instrumented fake: speak() blocks >= play_s (default 5s)."""

    name = "slow_fake"

    def __init__(self, play_s: float = 5.0) -> None:
        self.play_s = play_s
        self.starts: list[tuple[float, str]] = []
        self.ends: list[tuple[float, str]] = []
        self.stale_drops = 0

    def available(self) -> bool:
        return True

    def stop(self) -> None:
        return None

    def speak(self, text: str, cancel_event: threading.Event | None = None) -> bool:
        t0 = time.time()
        self.starts.append((t0, text))
        deadline = t0 + self.play_s
        while time.time() < deadline:
            if cancel_event is not None and cancel_event.is_set():
                self.ends.append((time.time(), text))
                return False
            time.sleep(0.05)
        self.ends.append((time.time(), text))
        return True


class MessageQueue124Tests(unittest.TestCase):
    def test_bare_tts_enabled_is_false_without_config(self) -> None:
        """Documents the 0.0.123 skip defect precondition."""
        self.assertFalse(tts_enabled())
        self.assertTrue(tts_enabled({"tts": {"enabled": True}}))

    def test_wait_with_config_uses_drain_future_not_skip(self) -> None:
        reset_tts(reason="test124")
        q = get_speech_queue()
        q.backend = SlowSpeechBackend(play_s=0.2)
        q.configure_turn(conversation_id="c", epoch=7)
        q.start()
        q.enqueue(
            SpeechItem(text="hello drain", kind="final", conversation_id="c", epoch=7)
        )
        q.mark_speech_turn_complete(reason="test")
        cancel = threading.Event()
        item = QueueItem(
            request_id="r1",
            source="user",
            kind="command",
            text="hello",
            enqueued_at=time.time(),
            execute_allowed=False,
        )
        t0 = time.time()
        result = wait_associated_speech(
            item,
            cancel,
            prompt_config={"tts": {"enabled": True}},
            timeout=5.0,
        )
        elapsed = time.time() - t0
        self.assertEqual(result, "complete")
        self.assertGreaterEqual(elapsed, 0.15)
        self.assertNotEqual(result, "skipped")

    def test_wait_without_config_is_explicit_silent_not_skipped(self) -> None:
        cancel = threading.Event()
        item = QueueItem(
            request_id="r2",
            source="user",
            kind="command",
            text="x",
            enqueued_at=time.time(),
            execute_allowed=False,
        )
        result = wait_associated_speech(item, cancel, prompt_config=None, timeout=1.0)
        self.assertEqual(result, "silent_tts_disabled")
        self.assertNotEqual(result, "skipped")

    def test_five_second_playback_fifo_no_overlap(self) -> None:
        """Phase 3: 5s fake playback; alpha..echo; timestamps prove drain before next."""
        reset_tts(reason="test124_fifo")
        backend = SlowSpeechBackend(play_s=5.0)
        queue = get_speech_queue()
        queue.backend = backend
        queue.start()
        epoch_box = {"n": 0}
        dispatch_at: list[float] = []
        play_end_at: list[float] = []
        order: list[str] = []
        hold = threading.Event()
        hold.clear()

        def runner(item: QueueItem) -> dict[str, Any]:
            if item.text == "Say alpha":
                hold.wait(timeout=2.0)
            dispatch_at.append(time.time())
            order.append(item.text)
            epoch_box["n"] += 1
            ep = epoch_box["n"]
            queue.configure_turn(conversation_id="mq124", epoch=ep)
            ok = queue.enqueue(
                SpeechItem(
                    text=item.text,
                    kind="final",
                    conversation_id="mq124",
                    epoch=ep,
                )
            )
            queue.mark_speech_turn_complete(reason="test")
            return {"state": "Completed" if ok else "Error", "result_text": item.text}

        def waiter(item: QueueItem, cancel: threading.Event) -> str:
            # Same path as production: config-enabled + drain Future.
            result = wait_associated_speech(
                item,
                cancel,
                prompt_config={"tts": {"enabled": True}},
                timeout=60.0,
            )
            play_end_at.append(time.time())
            return result

        mq = MessageQueue(
            turn_runner=runner,
            speech_waiter=waiter,
            max_pending=8,
            cancel_hooks=lambda _i: queue.cancel(release_gate=True),
        )
        phrases = [
            "Say alpha",
            "Say bravo",
            "Say charlie",
            "Say delta",
            "Say echo",
        ]
        try:
            ids = []
            first = mq.enqueue(phrases[0], execute_allowed=False)
            self.assertTrue(first["started"])
            ids.append(first["request_id"])
            # Enqueue remaining while first is held before speech.
            for p in phrases[1:]:
                r = mq.enqueue(p, execute_allowed=False)
                self.assertTrue(r["ok"], r)
                self.assertFalse(r["started"], r)
                ids.append(r["request_id"])
            snap = mq.snapshot()
            self.assertEqual(snap["pending_count"], 4)
            self.assertEqual(len(snap["pending"]), 4)
            hold.set()

            deadline = time.time() + 60.0
            while time.time() < deadline:
                if not mq.snapshot()["has_work"]:
                    break
                time.sleep(0.05)
            else:
                self.fail(f"timeout {mq.snapshot()}")

            self.assertEqual(len(set(ids)), 5)
            self.assertEqual(order, phrases)
            self.assertEqual(len(backend.starts), 5)
            self.assertEqual(len(backend.ends), 5)
            self.assertEqual(len(dispatch_at), 5)
            self.assertEqual(len(play_end_at), 5)
            # Each next dispatch starts only after previous playback completion.
            for i in range(1, 5):
                self.assertGreaterEqual(
                    dispatch_at[i],
                    play_end_at[i - 1] - 0.05,
                    msg=(
                        f"dispatch[{i}]={dispatch_at[i]:.3f} before "
                        f"play_end[{i-1}]={play_end_at[i-1]:.3f}"
                    ),
                )
            # Each playback lasted ~5s
            for (t0, _), (t1, _) in zip(backend.starts, backend.ends):
                self.assertGreaterEqual(t1 - t0, 4.5)
            self.assertEqual(backend.stale_drops, 0)
        finally:
            mq.shutdown(timeout=2.0)
            queue.cancel(release_gate=True)


if __name__ == "__main__":
    unittest.main()
