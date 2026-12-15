"""0.0.110: stream/final reconcile must not duplicate spoken prefixes."""

from __future__ import annotations

import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from context.speech_safe import SpeechSafeState, strip_for_speech
from context.speech_scheduler import SpeechScheduler, TTSConfig
from context.tts_local import LocalTTSBackend, SpeechItem, SpeechQueue


class SpeakOnlyBackend(LocalTTSBackend):
    name = "speak_only"

    def __init__(self) -> None:
        super().__init__()
        self.spoken: list[str] = []
        self._lock = threading.Lock()

    def available(self) -> bool:
        return True

    def speak(self, text: str, *, cancel_event=None) -> bool:
        if cancel_event is not None and cancel_event.is_set():
            return False
        with self._lock:
            self.spoken.append(text)
        time.sleep(0.01)
        return True

    def stop(self) -> None:
        return None


class PrepBackend(LocalTTSBackend):
    name = "prep"

    def __init__(self) -> None:
        super().__init__()
        self.synth_delay = 0.15

    def available(self) -> bool:
        return True

    def prepare_utterance(self, text: str, *, cancel_event=None, announce: bool = True):
        del announce
        time.sleep(self.synth_delay)
        if cancel_event is not None and cancel_event.is_set():
            return None
        path = f"/tmp/vega110-{abs(hash((text, time.time()))) % 10_000_000}.wav"
        Path(path).write_bytes(b"RIFF....")
        return path

    def play_utterance(self, path, *, cancel_event=None) -> bool:
        del path
        if cancel_event is not None and cancel_event.is_set():
            return False
        time.sleep(0.02)
        return True

    def speak(self, text: str, *, cancel_event=None) -> bool:
        del text
        if cancel_event is not None and cancel_event.is_set():
            return False
        return True

    def stop(self) -> None:
        return None


class SpeechSafeReconcileTests(unittest.TestCase):
    def test_identical_final_suffix_only(self) -> None:
        s = SpeechSafeState()
        spoken = (
            "Docker packages applications with their dependencies so they run "
            "the same everywhere."
        )
        s.spoken_chunks = [spoken]
        s.spoken_text = spoken
        full = spoken + " Containers share the host kernel."
        gap = s.unspoken_remainder(full)
        self.assertTrue(gap.startswith("Containers"))
        self.assertNotIn("Docker packages", gap)

    def test_markup_cleaned_final_does_not_replay_prefix(self) -> None:
        s = SpeechSafeState()
        spoken = "Docker is a platform for containers."
        s.spoken_chunks = [spoken]
        s.spoken_text = spoken
        cleaned = "Docker is a platform for containers. It isolates processes."
        gap = s.unspoken_remainder(cleaned)
        self.assertEqual(gap, "It isolates processes.")
        self.assertFalse(s.speech_plan_diverges(cleaned))

    def test_material_conflict_detected(self) -> None:
        s = SpeechSafeState()
        s.spoken_text = "Alpha beta gamma delta epsilon."
        s.spoken_chunks = [s.spoken_text]
        self.assertTrue(s.speech_plan_diverges("Completely different answer about ships."))

    def test_markup_strip_keeps_word_prefix(self) -> None:
        s = SpeechSafeState()
        s.spoken_text = "Hello Docker fans everywhere today."
        s.spoken_chunks = [s.spoken_text]
        cleaned = strip_for_speech(
            "Hello **Docker** fans everywhere today. More detail follows."
        )
        gap = s.unspoken_remainder(cleaned)
        self.assertIn("More", gap)
        self.assertNotIn("Hello Docker fans everywhere today", gap)


class SchedulerReconcileTests(unittest.TestCase):
    def test_complete_after_stream_does_not_reenqueue_prefix(self) -> None:
        backend = SpeakOnlyBackend()
        q = SpeechQueue(backend=backend)
        cfg = TTSConfig(
            enabled=True,
            max_spoken_sentences=99,
            max_spoken_chars=50_000,
            grace_ms=10_000,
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
                    user_text="Tell me more about Docker.",
                )
        sched.queue.backend = backend
        # Need a following sentence so the splitter releases the first phrase.
        # Three sentences: first held (<90), second merges past min, third releases hold.
        stream = (
            "Docker packages apps with deps so they run the same everywhere on hosts. "
            "It ships a lightweight runtime for isolated processes safely. "
            "Teams share one image across laptops and production servers easily. "
        )
        sched.on_final_marker()
        sched.on_text_chunk(stream, authorized_final=True)
        deadline = time.time() + 3
        while time.time() < deadline and not backend.spoken:
            time.sleep(0.02)
        self.assertTrue(backend.spoken, "expected streamed fragment")
        final = (
            "Docker packages apps with deps so they run the same everywhere on hosts. "
            "It ships a lightweight runtime for isolated processes safely. "
            "Teams share one image across laptops and production servers easily. "
            "Containers share the host kernel and start faster than virtual machines."
        )
        sched.complete(model_output=final)
        deadline = time.time() + 4
        while time.time() < deadline:
            joined = " ".join(backend.spoken)
            if "Containers share the host kernel" in joined and not sched.queue.snapshot()["active"]:
                break
            time.sleep(0.05)
        joined = " ".join(backend.spoken)
        self.assertEqual(joined.count("Docker packages apps"), 1)
        self.assertIn("Containers share the host kernel", joined)
        sched.cancel(release_gate=False)


class StaleEpochTests(unittest.TestCase):
    def test_cancel_during_synth_drops_stale_play(self) -> None:
        backend = PrepBackend()
        q = SpeechQueue(backend=backend)
        q.configure_turn(conversation_id="c1", epoch=4)
        q.start()
        q.enqueue(
            SpeechItem(
                "Long fragment that should be cancelled.",
                kind="fragment",
                conversation_id="c1",
                epoch=4,
            )
        )
        time.sleep(0.05)
        q.cancel(release_gate=False)
        snap_epoch = q.snapshot()["epoch"]
        q.configure_turn(conversation_id="c1", epoch=snap_epoch)
        q.enqueue(
            SpeechItem(
                "Only this final should play.",
                kind="final",
                conversation_id="c1",
                epoch=snap_epoch,
            )
        )
        deadline = time.time() + 4
        while time.time() < deadline:
            snap = q.snapshot()
            if (
                not snap["active"]
                and snap["spoken_count"] >= 1
                and "Only this final" in (snap.get("spoken_text") or "")
            ):
                break
            time.sleep(0.05)
        spoken = q.snapshot()["spoken_text"]
        self.assertIn("Only this final should play.", spoken)
        self.assertNotIn("Long fragment that should be cancelled.", spoken)


class MarkSpeechCompleteGateTests(unittest.TestCase):
    def test_mark_complete_waits_for_pending_synth(self) -> None:
        backend = SpeakOnlyBackend()
        q = SpeechQueue(backend=backend)
        q.configure_turn(conversation_id="c1", epoch=1)
        with q._lock:
            q._pending_synth = 1
            q._speaking = False
            q._q.clear()
        with mock.patch.object(q, "_gate_end_turn") as end:
            q.mark_speech_turn_complete(reason="scheduler_complete")
            end.assert_not_called()
        with q._lock:
            q._pending_synth = 0
        with mock.patch.object(q, "_gate_end_turn") as end:
            q.mark_speech_turn_complete(reason="scheduler_complete")
            end.assert_called_once()


if __name__ == "__main__":
    unittest.main()
