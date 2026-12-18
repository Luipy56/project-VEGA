"""0.0.111: ListeningGate must not block mic after TTS + listener restart."""

from __future__ import annotations

import time
import unittest

from listen.listening_gate import reset_listening_gate_for_tests


class StickyCeiling111Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = reset_listening_gate_for_tests()
        self.gate.configure(protection_enabled=True, resume_delay_ms=0)

    def tearDown(self) -> None:
        reset_listening_gate_for_tests()

    def _wait_open(self) -> None:
        deadline = time.time() + 1.0
        while self.gate.is_suppressing() and time.time() < deadline:
            time.sleep(0.01)
        self.assertFalse(self.gate.is_suppressing())

    def test_release_keeps_ceiling_for_delayed_echo(self) -> None:
        """0.0.95: contaminated sids still drop after resume delay."""
        self.gate.activate(reason="tts", conversation_id="c1")
        self.gate.note_recognition_session(12)
        self.gate.note_recognition_session(15)
        self.gate.end_turn(reason="ok")
        self._wait_open()
        self.assertEqual(self.gate.snapshot()["session_ceiling"], 15)
        drop, reason = self.gate.evaluate_transcription(session_id=12)
        self.assertTrue(drop)
        self.assertEqual(reason, "contaminated_session")
        drop, reason = self.gate.evaluate_transcription(session_id=3)
        self.assertTrue(drop)
        self.assertEqual(reason, "session_ceiling")
        # Fresh sessions above ceiling are accepted.
        self.assertFalse(self.gate.should_drop_transcription(session_id=16))

    def test_listener_enable_clears_sticky_ceiling(self) -> None:
        self.gate.activate(reason="tts", conversation_id="c1")
        self.gate.note_recognition_session(20)
        self.gate.end_turn(reason="ok")
        self._wait_open()
        self.assertTrue(self.gate.should_drop_transcription(session_id=1))
        self.gate.clear_session_contamination(reason="listener_enable")
        self.assertFalse(self.gate.should_drop_transcription(session_id=1))
        self.assertFalse(self.gate.should_drop_transcription(session_id=20))
        self.assertIsNone(self.gate.snapshot()["session_ceiling"])

    def test_release_delay_sessions_are_contaminated(self) -> None:
        self.gate.configure(protection_enabled=True, resume_delay_ms=50)
        self.gate.activate(reason="tts", conversation_id="c1")
        self.gate.note_recognition_session(5)
        self.gate.end_turn(reason="ok")
        # A session observed during the resume delay is still inside protection.
        self.gate.note_recognition_session(99)
        self.assertTrue(self.gate.is_suppressing())
        self._wait_open()
        self.assertEqual(self.gate.snapshot()["session_ceiling"], 99)
        self.assertTrue(self.gate.should_drop_transcription(session_id=99))
        self.assertTrue(self.gate.should_drop_transcription(session_id=5))
        # A session that starts after release stays usable.
        self.assertFalse(self.gate.should_drop_transcription(session_id=100))

    def test_record_drop_does_not_raise_ceiling_after_release(self) -> None:
        self.gate.activate(reason="tts", conversation_id="c1")
        self.gate.note_recognition_session(4)
        self.gate.end_turn(reason="ok")
        self._wait_open()
        self.gate.record_drop(
            event_type="final",
            text_len=4,
            reason="session_ceiling",
            session_id=1,
        )
        # Ceiling stays at speaking-turn max; low restart sid must not raise it.
        self.assertEqual(self.gate.snapshot()["session_ceiling"], 4)
        self.assertNotIn(1, self.gate.snapshot().get("blocked_sessions", set()) or set())
        # blocked set is not in snapshot — check via evaluate still ceiling-based
        drop, reason = self.gate.evaluate_transcription(session_id=1)
        self.assertTrue(drop)
        self.assertEqual(reason, "session_ceiling")

    def test_evaluate_reasons(self) -> None:
        self.gate.activate(reason="tts", conversation_id="c1")
        drop, reason = self.gate.evaluate_transcription(session_id=1)
        self.assertTrue(drop)
        self.assertEqual(reason, "tts_playback")
        self.gate.end_turn(reason="ok")
        self._wait_open()
        drop, reason = self.gate.evaluate_transcription(session_id=99)
        self.assertFalse(drop)
        self.assertEqual(reason, "")

    def test_diagnostics_safe_fields(self) -> None:
        d = self.gate.diagnostics()
        for key in (
            "turn_open",
            "suppressing",
            "release_pending",
            "session_ceiling",
            "drop_count",
            "blocked_session_count",
        ):
            self.assertIn(key, d)
        self.assertNotIn("pcm", d)
        self.assertNotIn("audio", d)

    def test_compact_mode_listener_restart_simulation(self) -> None:
        """TTS → release → disable/enable listener → low session ids accepted."""
        self.gate.activate(reason="enqueue:final", conversation_id="c1")
        for sid in (8, 9, 10):
            self.gate.note_recognition_session(sid)
        self.gate.end_turn(reason="ok")
        self._wait_open()
        self.assertTrue(self.gate.should_drop_transcription(session_id=1))
        # Compact Mode toggles Always Listening off/on.
        self.gate.clear_session_contamination(reason="listener_enable")
        for sid in (1, 2, 3):
            self.assertFalse(
                self.gate.should_drop_transcription(session_id=sid),
                f"session {sid} still blocked",
            )


class ManagerEnableClearsGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = reset_listening_gate_for_tests()
        self.gate.configure(protection_enabled=True, resume_delay_ms=0)

    def tearDown(self) -> None:
        reset_listening_gate_for_tests()

    def test_set_enabled_true_clears_contamination(self) -> None:
        import threading
        from unittest.mock import MagicMock

        from listen.manager import AlwaysListenManager

        self.gate.activate(reason="tts", conversation_id="c1")
        self.gate.note_recognition_session(30)
        self.gate.end_turn(reason="ok")
        deadline = time.time() + 1
        while self.gate.is_suppressing() and time.time() < deadline:
            time.sleep(0.01)
        self.assertTrue(self.gate.should_drop_transcription(session_id=1))

        mgr = AlwaysListenManager.__new__(AlwaysListenManager)
        mgr._lock = threading.RLock()
        mgr.enabled = False
        mgr._stopping = False
        mgr.phase = "disabled"
        mgr.engine = "apple"
        mgr.locale = "en_US"
        mgr.on_device = True
        mgr._recovery_attempt = 0
        mgr._apple = MagicMock()
        mgr._whisper = MagicMock()
        mgr._active = MagicMock(return_value=mgr._apple)
        mgr._cancel_recovery = MagicMock()
        mgr._cancel_extended = MagicMock()
        mgr._emit_state = MagicMock()
        mgr._schedule_recovery = MagicMock()
        mgr._is_fatal = MagicMock(return_value=False)
        mgr.snapshot = MagicMock(return_value=MagicMock())
        mgr.set_enabled(True)
        self.assertIsNone(self.gate.snapshot()["session_ceiling"])
        self.assertFalse(self.gate.should_drop_transcription(session_id=1))


if __name__ == "__main__":
    unittest.main()
