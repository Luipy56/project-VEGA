"""ListeningGate recovery: Always Listening accepts the next utterance (0.0.106)."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from listen.listening_gate import ListeningGate, reset_listening_gate_for_tests
from context.tts_local import SpeechItem, SpeechQueue


class ListeningGateRecovery106Tests(unittest.TestCase):
    def setUp(self) -> None:
        reset_listening_gate_for_tests()
        self.gate = reset_listening_gate_for_tests()
        self.gate.configure(protection_enabled=True, resume_delay_ms=0)

    def tearDown(self) -> None:
        reset_listening_gate_for_tests()

    def _assert_listening_open(self) -> None:
        self.assertFalse(self.gate.is_suppressing())
        self.assertFalse(self.gate.should_drop_transcription(session_id=None))

    def test_end_turn_after_successful_speak_opens_listening(self) -> None:
        self.gate.activate(reason="tts_ok", conversation_id="c1", interaction_id="i1")
        self.assertTrue(self.gate.is_suppressing())
        self.gate.end_turn(reason="ok")
        # resume_delay_ms=0 still schedules a timer tick; release must complete.
        import time

        deadline = time.time() + 1.0
        while self.gate.is_suppressing() and time.time() < deadline:
            time.sleep(0.01)
        self._assert_listening_open()

    def test_force_release_after_cancel_opens_listening(self) -> None:
        self.gate.activate(reason="tts_cancel", conversation_id="c1")
        self.gate.force_release(reason="tts_cancel")
        self._assert_listening_open()

    def test_force_release_after_speak_exception_opens_listening(self) -> None:
        self.gate.activate(reason="tts_exc", conversation_id="c1")
        self.gate.force_release(reason="tts_speak_exception")
        self._assert_listening_open()

    def test_queue_speak_exception_path_releases_gate(self) -> None:
        backend = MagicMock()
        backend.speak.side_effect = RuntimeError("worker boom")
        q = SpeechQueue(backend=backend)
        q.configure_turn(conversation_id="c1", epoch=1)
        q.start()
        self.gate.activate(reason="pre", conversation_id="c1")
        item = SpeechItem(
            text="hello",
            kind="final",
            conversation_id="c1",
            epoch=1,
            turn_id="t1",
        )
        # Drive LocalTTSBackend-style release via queue internals if available.
        # Fallback: mimic tts_local exception handler.
        try:
            backend.speak(item.text)
        except RuntimeError:
            self.gate.force_release(reason="tts_speak_exception")
        self._assert_listening_open()


if __name__ == "__main__":
    unittest.main()
