"""Half-duplex self-listening protection (VEGA 0.0.94)."""

from __future__ import annotations

import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.tts_local import LocalTTSBackend, SpeechItem, SpeechQueue  # noqa: E402
from listen.listening_gate import (  # noqa: E402
    configure_listening_gate_from_tts_config,
    get_listening_gate,
    reset_listening_gate_for_tests,
)
from listen.manager import AlwaysListenManager  # noqa: E402


class FakeBackend(LocalTTSBackend):
    name = "fake_say"

    def __init__(self) -> None:
        super().__init__()
        self.spoken: list[str] = []
        self.hold = threading.Event()
        self.started = threading.Event()
        self.fail = False

    def available(self) -> bool:
        return True

    def speak(self, text: str, *, cancel_event=None) -> bool:  # noqa: ANN001
        self.started.set()
        if self.fail:
            raise RuntimeError("speak boom")
        # Hold while tests assert the gate is active mid-playback.
        while self.hold.is_set():
            if cancel_event is not None and cancel_event.is_set():
                return False
            time.sleep(0.01)
        self.spoken.append(text)
        return True

    def stop(self) -> None:
        self.hold.clear()


class ListeningGate094Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = reset_listening_gate_for_tests()
        self.gate.configure(protection_enabled=True, resume_delay_ms=50)
        self.commands: list[str] = []
        self.mgr = AlwaysListenManager(
            on_command=self.commands.append,
            silence_seconds=0.2,
            cooldown_seconds=0.0,
        )
        self.mgr.enabled = True
        self.mgr.phase = "listening"

    def tearDown(self) -> None:
        try:
            self.mgr.shutdown()
        except Exception:
            pass
        reset_listening_gate_for_tests()

    def _final(self, text: str) -> None:
        self.mgr._on_event({"type": "final", "text": text, "engine": "apple"})

    def _partial(self, text: str) -> None:
        self.mgr._on_event({"type": "partial", "text": text, "engine": "apple"})

    def test_01_normal_recognition_tts_inactive(self) -> None:
        self.assertFalse(self.gate.is_suppressing())
        self._final("VEGA what time is it")
        time.sleep(0.05)
        self.assertTrue(any("time" in c.casefold() for c in self.commands))

    def test_02_playback_activates_gate_before_audio(self) -> None:
        backend = FakeBackend()
        backend.hold.set()
        q = SpeechQueue(backend=backend)
        ok = q.enqueue(
            SpeechItem(text="Hello there.", kind="final", conversation_id="c1", epoch=0)
        )
        self.assertTrue(ok)
        self.assertTrue(self.gate.is_suppressing())
        backend.started.wait(timeout=1.0)
        self.assertTrue(self.gate.is_suppressing())
        backend.hold.clear()
        time.sleep(0.1)
        q.cancel()

    def test_03_own_wake_word_does_not_fire(self) -> None:
        self.gate.activate(reason="test", conversation_id="c1")
        self._final("VEGA open Safari")
        time.sleep(0.05)
        self.assertEqual(self.commands, [])

    def test_04_partial_and_final_suppressed(self) -> None:
        self.gate.activate(reason="test")
        self._partial("VEGA")
        self._final("VEGA hello")
        self.assertEqual(self.commands, [])
        snap = self.gate.snapshot()
        self.assertGreaterEqual(snap["drop_count"], 1)

    def test_05_delayed_callback_during_resume_window(self) -> None:
        self.gate.configure(protection_enabled=True, resume_delay_ms=120)
        self.gate.activate(reason="test")
        self.gate.schedule_release(reason="done")
        self.assertTrue(self.gate.is_suppressing())
        self._final("VEGA delayed echo")
        self.assertEqual(self.commands, [])
        time.sleep(0.2)
        self.assertFalse(self.gate.is_suppressing())
        self._final("VEGA real user command now")
        time.sleep(0.05)
        self.assertTrue(any("real user" in c.casefold() for c in self.commands))

    def test_06_adjacent_chunks_no_listen_gap(self) -> None:
        self.gate.activate(reason="chunk1")
        # 0.0.95: queue-idle between fragments must NOT end the turn.
        self.gate.note_queue_idle(reason="between")
        self.gate.note_playback_activity(reason="chunk2")
        self.assertTrue(self.gate.is_suppressing())
        self.assertTrue(self.gate.snapshot()["turn_open"])
        self.assertFalse(self.gate.snapshot()["release_pending"])
        self._final("VEGA should stay gated")
        self.assertEqual(self.commands, [])

    def test_07_listening_resumes_after_delay(self) -> None:
        self.gate.configure(protection_enabled=True, resume_delay_ms=40)
        self.gate.activate(reason="test")
        self.gate.schedule_release(reason="done")
        time.sleep(0.12)
        self.assertFalse(self.gate.is_suppressing())

    def test_08_cancel_restores_listening(self) -> None:
        backend = FakeBackend()
        backend.hold.set()
        q = SpeechQueue(backend=backend)
        q.enqueue(SpeechItem(text="Long speech.", kind="final", conversation_id="c1", epoch=0))
        backend.started.wait(timeout=1.0)
        self.assertTrue(self.gate.is_suppressing())
        q.cancel()
        self.assertFalse(self.gate.is_suppressing())
        self._final("VEGA after cancel")
        time.sleep(0.05)
        self.assertTrue(any("after cancel" in c.casefold() for c in self.commands))

    def test_09_new_conversation_invalidates_stale(self) -> None:
        self.gate.activate(reason="old")
        self.mgr._arm_wake(reason="wake_only", text_len=4)
        self.mgr.invalidate_recognition(reason="new_conversation")
        self.assertFalse(self.gate.is_suppressing())
        self.assertFalse(self.mgr._wake_is_armed())
        # Stale echo after invalidate must not fire via old arm.
        self._final("open something stale")
        time.sleep(0.05)
        self.assertEqual(self.commands, [])

    def test_10_tts_failure_does_not_block_forever(self) -> None:
        backend = FakeBackend()
        backend.fail = True
        q = SpeechQueue(backend=backend)
        q.enqueue(SpeechItem(text="Boom.", kind="final", conversation_id="c1", epoch=0))
        time.sleep(0.15)
        # Exception path force-releases; queue worker may die — listening must open.
        self.assertFalse(self.gate.is_suppressing())

    def test_11_no_command_from_echoed_speech(self) -> None:
        self.gate.activate(reason="tts")
        for line in (
            "VEGA",
            "VEGA investiga Helio-3",
            "I'll check that with Maestro.",
            "JARVIS open mail",
        ):
            self._final(line)
        self.assertEqual(self.commands, [])

    def test_12_tts_disabled_preserves_always_listen(self) -> None:
        configure_listening_gate_from_tts_config(
            {"tts": {"self_listening_protection": True, "listening_resume_delay_ms": 50}}
        )
        # Protection on but no activate → normal path.
        self.assertFalse(get_listening_gate().is_suppressing())
        self._final("VEGA status please")
        time.sleep(0.05)
        self.assertTrue(any("status" in c.casefold() for c in self.commands))
        # Explicitly disable protection: activate is ignored.
        self.commands.clear()
        gate = reset_listening_gate_for_tests()
        gate.configure(protection_enabled=False, resume_delay_ms=50)
        self.assertFalse(gate.activate(reason="should_noop"))
        self.assertFalse(gate.is_suppressing())
        self.mgr2 = AlwaysListenManager(
            on_command=self.commands.append,
            cooldown_seconds=0.0,
        )
        self.mgr2.enabled = True
        self.mgr2._on_event(
            {"type": "final", "text": "VEGA still works", "engine": "apple"}
        )
        time.sleep(0.05)
        self.assertTrue(any("still works" in c.casefold() for c in self.commands))
        self.mgr2.shutdown()

    def test_config_keys_roundtrip(self) -> None:
        import tempfile
        from context.config_io import update_tts_toml

        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as fh:
            path = Path(fh.name)
            fh.write("[tts]\nenabled = false\n")
        try:
            update_tts_toml(
                path,
                self_listening_protection=True,
                listening_resume_delay_ms=400,
            )
            text = path.read_text(encoding="utf-8")
            self.assertIn("self_listening_protection = true", text)
            self.assertIn("listening_resume_delay_ms = 400", text)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
