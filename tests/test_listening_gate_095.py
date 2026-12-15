"""0.0.95 regressions: delayed Apple finals after 0.0.94's 400 ms release."""

from __future__ import annotations

import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.tts_local import LocalTTSBackend, SpeechItem, SpeechQueue  # noqa: E402
from listen.listening_gate import reset_listening_gate_for_tests  # noqa: E402
from listen.manager import AlwaysListenManager  # noqa: E402


class FakeBackend(LocalTTSBackend):
    name = "fake_say"

    def __init__(self, *, delay_s: float = 0.02) -> None:
        super().__init__()
        self.delay_s = delay_s
        self.spoken: list[str] = []
        self.hold = threading.Event()
        self.started = threading.Event()

    def available(self) -> bool:
        return True

    def speak(self, text: str, *, cancel_event=None) -> bool:  # noqa: ANN001
        self.started.set()
        while self.hold.is_set():
            if cancel_event is not None and cancel_event.is_set():
                return False
            time.sleep(0.01)
        time.sleep(self.delay_s)
        self.spoken.append(text)
        return True

    def stop(self) -> None:
        self.hold.clear()


class ListeningGate095Tests(unittest.TestCase):
    """These cases fail under 0.0.94 time-only release semantics."""

    def setUp(self) -> None:
        self.gate = reset_listening_gate_for_tests()
        self.gate.configure(protection_enabled=True, resume_delay_ms=50)
        self.commands: list[str] = []
        self.flushes = 0
        self.mgr = AlwaysListenManager(
            on_command=self.commands.append,
            cooldown_seconds=0.0,
        )
        self.mgr.enabled = True
        self.mgr.phase = "listening"

        def _flush(_reason: str) -> None:
            self.flushes += 1

        # Register after AlwaysListenManager (it sets its own end-turn hook).
        self.gate.add_end_turn_hook(_flush)

    def tearDown(self) -> None:
        try:
            self.mgr.shutdown()
        except Exception:
            pass
        reset_listening_gate_for_tests()

    def _final(self, text: str, *, session_id: int | None = None) -> None:
        ev: dict = {"type": "final", "text": text, "engine": "apple"}
        if session_id is not None:
            ev["session_id"] = session_id
        self.mgr._on_event(ev)

    def test_01_final_after_400ms_window_still_dropped(self) -> None:
        """0.0.94 released after 400ms; delayed echo final must still drop."""
        self.gate.begin_turn(reason="tts", conversation_id="c1", interaction_id="t1")
        self._final("VEGA echo while speaking", session_id=7)
        self.gate.end_turn(reason="turn_done")
        # Wait past the original 400 ms resume window (and our shorter test delay).
        time.sleep(0.55)
        self.assertFalse(self.gate.is_suppressing())
        before = list(self.commands)
        self._final("VEGA delayed echo after release", session_id=7)
        time.sleep(0.05)
        self.assertEqual(self.commands, before)

    def test_02_recognition_completes_after_tts_ended(self) -> None:
        self.gate.begin_turn(reason="tts")
        self.gate.note_recognition_session(3)
        self.gate.end_turn(reason="done")
        time.sleep(0.12)
        self._final("VEGA open Safari from echo", session_id=3)
        time.sleep(0.05)
        self.assertEqual(self.commands, [])

    def test_03_variable_gaps_between_fragments(self) -> None:
        backend = FakeBackend(delay_s=0.02)
        q = SpeechQueue(backend=backend)
        q.enqueue(
            SpeechItem(text="First fragment.", kind="fragment", conversation_id="c", epoch=0)
        )
        time.sleep(0.08)
        # Queue idle, turn NOT complete — gate must remain open (0.0.94 released here).
        self.assertTrue(self.gate.snapshot()["turn_open"])
        self._final("VEGA mid-gap command", session_id=11)
        self.assertEqual(self.commands, [])
        q.enqueue(
            SpeechItem(text="Second fragment.", kind="fragment", conversation_id="c", epoch=0)
        )
        time.sleep(0.08)
        q.mark_speech_turn_complete(reason="test")
        time.sleep(0.15)
        self.assertGreaterEqual(self.flushes, 1)

    def test_04_say_exit_with_pending_callback(self) -> None:
        backend = FakeBackend(delay_s=0.01)
        q = SpeechQueue(backend=backend)
        q.enqueue(SpeechItem(text="Done.", kind="final", conversation_id="c", epoch=0))
        time.sleep(0.02)
        # Contaminate while the speaking turn is still open (audio/gate active).
        self.gate.note_recognition_session(9)
        q.mark_speech_turn_complete(reason="test")
        time.sleep(0.15)
        self._final("VEGA pending after say exit", session_id=9)
        self.assertEqual(self.commands, [])

    def test_05_spoken_wake_does_not_route(self) -> None:
        self.gate.begin_turn(reason="tts")
        for sid, line in (
            (1, "VEGA"),
            (1, "VEGA investiga Helio-3"),
            (1, "JARVIS open mail"),
        ):
            self._final(line, session_id=sid)
        self.gate.end_turn(reason="done")
        time.sleep(0.12)
        self._final("VEGA late wake", session_id=1)
        self.assertEqual(self.commands, [])

    def test_06_legitimate_user_after_recovery(self) -> None:
        self.gate.begin_turn(reason="tts")
        self.gate.note_recognition_session(4)
        self.gate.end_turn(reason="done")
        time.sleep(0.12)
        # Fresh Apple session after flush.
        self._final("VEGA status please", session_id=5)
        time.sleep(0.05)
        self.assertTrue(any("status" in c.casefold() for c in self.commands))

    def test_07_cancel_and_new_conversation_invalidate(self) -> None:
        self.gate.begin_turn(reason="tts")
        self.gate.note_recognition_session(2)
        q = SpeechQueue(backend=FakeBackend())
        q.enqueue(SpeechItem(text="Abort me.", kind="final", conversation_id="c", epoch=0))
        q.cancel()
        self.assertFalse(self.gate.snapshot()["turn_open"])
        self.mgr.invalidate_recognition(reason="new_conversation")
        self._final("open stale", session_id=2)
        time.sleep(0.05)
        self.assertEqual(self.commands, [])

    def test_08_end_turn_invokes_flush_hook_once(self) -> None:
        self.gate.begin_turn(reason="tts")
        self.gate.note_playback_activity(reason="f1")
        self.gate.note_playback_activity(reason="f2")
        self.gate.end_turn(reason="complete")
        time.sleep(0.05)
        self.assertEqual(self.flushes, 1)

    def test_09_queue_idle_does_not_end_turn(self) -> None:
        self.gate.begin_turn(reason="tts")
        self.gate.note_queue_idle(reason="between_fragments")
        self.assertTrue(self.gate.snapshot()["turn_open"])
        self.assertEqual(self.flushes, 0)
        self._final("VEGA still gated", session_id=8)
        self.assertEqual(self.commands, [])


if __name__ == "__main__":
    unittest.main()
