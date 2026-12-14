"""Speech-safe contract and local TTS queue (no live model)."""

from __future__ import annotations

import threading
import time
import unittest

from context.speech_safe import SpeechSafeState, split_speakable_sentences, strip_for_speech
from context.tts_local import LocalTTSBackend, SpeechItem, SpeechQueue


class StripTests(unittest.TestCase):
    def test_strips_markdown_and_code(self) -> None:
        raw = "Hello **world**. See `code` and ```\nblock\n``` end."
        out = strip_for_speech(raw)
        self.assertNotIn("**", out)
        self.assertNotIn("```", out)
        self.assertIn("Hello", out)
        self.assertIn("world", out)

    def test_sentence_split(self) -> None:
        sentences, rem = split_speakable_sentences("One. Two. Three")
        self.assertEqual(sentences, ["One.", "Two."])
        self.assertEqual(rem, "Three")


class SafeStateTests(unittest.TestCase):
    def test_provisional_not_display_until_final_marker(self) -> None:
        s = SpeechSafeState()
        self.assertEqual(s.on_text_chunk("Hi", authorized_final=False), "")
        self.assertEqual(s.display_text, "")
        self.assertEqual(s.provisional_text, "Hi")
        flushed = s.on_final_result_marker()
        self.assertEqual(flushed, "Hi")
        self.assertEqual(s.display_text, "Hi")
        self.assertEqual(s.final_answer_text, "Hi")
        more = s.on_text_chunk(" there.", authorized_final=True)
        self.assertEqual(more, " there.")
        self.assertEqual(s.display_text, "Hi there.")

    def test_tool_boundary_drops_provisional(self) -> None:
        s = SpeechSafeState()
        s.on_text_chunk("temp", authorized_final=False)
        s.on_tool_boundary()
        self.assertEqual(s.pending_buffer, "")
        self.assertEqual(s.on_final_result_marker(), "")

    def test_reconcile_prefers_model_output(self) -> None:
        s = SpeechSafeState()
        s.on_final_result_marker()
        s.on_text_chunk("AAAA", authorized_final=True)
        s.reconcile_final("BB")
        self.assertEqual(s.display_text, "BB")
        self.assertEqual(s.final_answer_text, "BB")


class FakeBackend(LocalTTSBackend):
    name = "fake"

    def __init__(self) -> None:
        super().__init__()
        self.spoken: list[str] = []

    def available(self) -> bool:
        return True

    def speak(self, text: str, *, cancel_event=None) -> bool:
        if cancel_event is not None and cancel_event.is_set():
            return False
        self.spoken.append(text)
        time.sleep(0.01)
        return True

    def stop(self) -> None:
        return None


class QueueTests(unittest.TestCase):
    def test_ordered_nonduplicate_and_epoch(self) -> None:
        backend = FakeBackend()
        q = SpeechQueue(backend=backend)
        q.configure_turn(conversation_id="c1", epoch=1)
        q.enqueue(SpeechItem("Hello world.", kind="fragment", conversation_id="c1", epoch=1))
        q.enqueue(SpeechItem("Hello world.", kind="fragment", conversation_id="c1", epoch=1))
        q.enqueue(SpeechItem("Next.", kind="fragment", conversation_id="c1", epoch=1))
        # stale epoch ignored
        q.enqueue(SpeechItem("STALE", kind="fragment", conversation_id="c1", epoch=0))
        deadline = time.time() + 2
        while time.time() < deadline and len(backend.spoken) < 2:
            time.sleep(0.02)
        self.assertEqual(backend.spoken, ["Hello world.", "Next."])

    def test_cancel_clears_pending(self) -> None:
        backend = FakeBackend()
        q = SpeechQueue(backend=backend)
        q.configure_turn(conversation_id="c1", epoch=2)
        q.enqueue(SpeechItem("One.", kind="fragment", conversation_id="c1", epoch=2))
        q.cancel()
        time.sleep(0.05)
        q.enqueue(SpeechItem("After cancel.", kind="fragment", conversation_id="c1", epoch=2))
        # cancel sets flag; reset needed for new work
        q.reset(reason="test")
        q.configure_turn(conversation_id="c1", epoch=2)
        q.enqueue(SpeechItem("After reset.", kind="fragment", conversation_id="c1", epoch=2))
        deadline = time.time() + 2
        while time.time() < deadline and "After reset." not in backend.spoken:
            time.sleep(0.02)
        self.assertIn("After reset.", backend.spoken)
        self.assertNotIn("After cancel.", backend.spoken)


if __name__ == "__main__":
    unittest.main()
