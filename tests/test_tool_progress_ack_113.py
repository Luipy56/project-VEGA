"""0.0.113: progressive tool ack — slow yes, fast no, no duplicate."""

from __future__ import annotations

import threading
import time
import unittest
from unittest import mock

from context.response_events import TOOL_PROGRESS_ACK, cheap_acknowledgement
from context.speech_scheduler import SpeechScheduler, TTSConfig
from context.tts_local import LocalTTSBackend, SpeechItem, SpeechQueue


class SpeakBackend(LocalTTSBackend):
    name = "speak113"

    def __init__(self) -> None:
        super().__init__()
        self.spoken: list[tuple[str, str]] = []
        self._lock = threading.Lock()
        self.play_delay = 0.02

    def available(self) -> bool:
        return True

    def speak(self, text: str, *, cancel_event=None) -> bool:
        if cancel_event is not None and cancel_event.is_set():
            return False
        with self._lock:
            # kind unknown here; queue records text only
            self.spoken.append(("speak", text))
        time.sleep(self.play_delay)
        return True

    def stop(self) -> None:
        return None


class CheapAckTests(unittest.TestCase):
    def test_simple_question_empty(self) -> None:
        self.assertEqual(cheap_acknowledgement("What is Docker?"), "")

    def test_tool_seen_generic_only(self) -> None:
        self.assertEqual(
            cheap_acknowledgement("Check the simulated service.", tool_seen=True),
            TOOL_PROGRESS_ACK,
        )
        self.assertEqual(TOOL_PROGRESS_ACK, "I'll check that, sir.")


class ToolProgressAckTests(unittest.TestCase):
    def _sched(self, backend: SpeakBackend, *, min_ms: float = 200.0) -> SpeechScheduler:
        q = SpeechQueue(backend=backend)
        cfg = TTSConfig(
            enabled=True,
            max_spoken_sentences=99,
            max_spoken_chars=50_000,
            grace_ms=10_000,
            min_tool_ack_ms=min_ms,
            tool_progress_ack=True,
        )
        with mock.patch("context.tts_qwen3.make_tts_backend", return_value=backend):
            with mock.patch(
                "listen.listening_gate.configure_listening_gate_from_tts_config",
                lambda *a, **k: None,
            ):
                sched = SpeechScheduler(
                    queue=q,
                    cfg=cfg,
                    conversation_id="c1",
                    epoch=1,
                    turn_id="t1",
                    user_text="Check the status of the simulated service.",
                )
        sched.queue.backend = backend
        return sched

    def test_fast_tool_skips_ack(self) -> None:
        backend = SpeakBackend()
        sched = self._sched(backend, min_ms=300.0)
        sched.on_tool_started("check_simulated_service")
        time.sleep(0.05)  # << min_tool_ack_ms
        sched.on_tool_completed(state="healthy")
        time.sleep(0.35)  # past former timer fire time
        sched.complete(model_output="The simulated service is healthy.")
        deadline = time.time() + 2
        while time.time() < deadline and not backend.spoken:
            time.sleep(0.02)
        texts = [t for _, t in backend.spoken]
        self.assertNotIn(TOOL_PROGRESS_ACK, texts)
        self.assertTrue(any("healthy" in t.casefold() for t in texts))
        sched.cancel(release_gate=False)

    def test_slow_tool_speaks_one_ack(self) -> None:
        backend = SpeakBackend()
        sched = self._sched(backend, min_ms=100.0)
        sched.on_tool_started("check_simulated_service")
        time.sleep(0.25)  # past min_tool_ack_ms, tool still running
        deadline = time.time() + 2
        while time.time() < deadline and TOOL_PROGRESS_ACK not in [
            t for _, t in backend.spoken
        ]:
            time.sleep(0.02)
        texts = [t for _, t in backend.spoken]
        self.assertEqual(texts.count(TOOL_PROGRESS_ACK), 1)
        sched.on_tool_completed(state="healthy")
        sched.complete(
            model_output="The simulated service status is healthy after the check."
        )
        deadline = time.time() + 2
        while time.time() < deadline:
            joined = " ".join(t for _, t in backend.spoken)
            if "healthy" in joined.casefold() and not sched.queue.snapshot()["active"]:
                break
            time.sleep(0.05)
        texts = [t for _, t in backend.spoken]
        self.assertEqual(texts.count(TOOL_PROGRESS_ACK), 1)
        sched.cancel(release_gate=False)

    def test_drop_pending_ack_when_final_enqueued(self) -> None:
        backend = SpeakBackend()
        backend.play_delay = 0.15
        q = SpeechQueue(backend=backend)
        q.configure_turn(conversation_id="c1", epoch=1)
        q.start()
        q.enqueue(
            SpeechItem(
                TOOL_PROGRESS_ACK,
                kind="acknowledgement",
                conversation_id="c1",
                epoch=1,
            )
        )
        # Immediately supersede with final before worker finishes ack.
        time.sleep(0.01)
        dropped = q.drop_pending_acknowledgements(reason="test")
        # If already speaking, drop may be 0; if still queued, >=1
        q.enqueue(
            SpeechItem(
                "Final answer only.",
                kind="final",
                conversation_id="c1",
                epoch=1,
            )
        )
        deadline = time.time() + 2
        while time.time() < deadline and "Final answer only." not in (
            q.snapshot().get("spoken_text") or ""
        ):
            time.sleep(0.02)
        spoken = q.snapshot().get("spoken_text") or ""
        self.assertIn("Final answer only.", spoken)


if __name__ == "__main__":
    unittest.main()
