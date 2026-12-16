#!/usr/bin/env python3
"""Phase 2A.1 — TTS cross-turn dedupe + MQ drain race (offline, barriers, no sleeps-as-sync)."""

from __future__ import annotations

import threading
import time
import unittest
from typing import Any

from context.message_queue import MessageQueue, QueueItem, wait_associated_speech
from context.tts_local import SpeechItem, SpeechQueue, get_speech_queue, reset_tts


class BarrierBackend:
    """Fake backend controlled by barriers (deterministic; no timing guesses)."""

    name = "barrier_fake"

    def __init__(self) -> None:
        self.synth_entered = threading.Event()
        self.allow_synth = threading.Event()
        self.play_entered = threading.Event()
        self.allow_play = threading.Event()
        self.spoken: list[str] = []
        self.use_prepare = True

    def available(self) -> bool:
        return True

    def stop(self) -> None:
        self.allow_synth.set()
        self.allow_play.set()

    def prepare_utterance(
        self,
        text: str,
        cancel_event: threading.Event | None = None,
        announce: bool = True,
    ) -> str:
        del announce
        self.synth_entered.set()
        # Wait until test allows synth to finish.
        while not self.allow_synth.wait(timeout=0.05):
            if cancel_event is not None and cancel_event.is_set():
                return ""
        return f"/tmp/vega-fake-{hash(text) & 0xFFFF:x}.wav"

    def play_utterance(
        self, path: str, cancel_event: threading.Event | None = None
    ) -> bool:
        del path
        self.play_entered.set()
        while not self.allow_play.wait(timeout=0.05):
            if cancel_event is not None and cancel_event.is_set():
                return False
        return True

    def speak(self, text: str, cancel_event: threading.Event | None = None) -> bool:
        # Fallback path if prepare not used.
        prepared = self.prepare_utterance(text, cancel_event=cancel_event)
        if not prepared:
            return False
        ok = self.play_utterance(prepared, cancel_event=cancel_event)
        if ok:
            self.spoken.append(text)
        return ok

    def set_speech_phase_callback(self, cb: Any) -> None:
        self._phase_cb = cb


class CrossTurnDedupeTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_tts(reason="phase2a1_dedupe")

    def test_identical_text_allowed_across_epochs(self) -> None:
        q = get_speech_queue()
        be = BarrierBackend()
        be.allow_synth.set()
        be.allow_play.set()
        q.backend = be
        q.start()
        text = "Your favorite color is blue."
        q.configure_turn(conversation_id="c", epoch=1)
        self.assertTrue(
            q.enqueue(SpeechItem(text=text, kind="final", conversation_id="c", epoch=1))
        )
        q.mark_speech_turn_complete(reason="t1")
        self.assertEqual(q.wait_turn_drain(epoch=1, timeout=5.0), "complete")

        q.configure_turn(conversation_id="c", epoch=2)
        self.assertTrue(
            q.enqueue(SpeechItem(text=text, kind="final", conversation_id="c", epoch=2)),
            msg="identical final must enqueue on a new epoch",
        )
        q.mark_speech_turn_complete(reason="t2")
        self.assertEqual(q.wait_turn_drain(epoch=2, timeout=5.0), "complete")

    def test_intra_turn_duplicate_still_rejected(self) -> None:
        q = get_speech_queue()
        be = BarrierBackend()
        be.allow_synth.set()
        be.allow_play.set()
        q.backend = be
        q.start()
        q.configure_turn(conversation_id="c", epoch=3)
        item = SpeechItem(text="same", kind="final", conversation_id="c", epoch=3)
        self.assertTrue(q.enqueue(item))
        self.assertFalse(q.enqueue(item))


class PrematureDrainTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_tts(reason="phase2a1_drain")

    def test_mark_complete_does_not_drain_during_synth(self) -> None:
        q = get_speech_queue()
        be = BarrierBackend()
        # Hold synthesis open.
        be.allow_synth.clear()
        be.allow_play.clear()
        q.backend = be
        q.start()
        q.configure_turn(conversation_id="c", epoch=9)
        self.assertTrue(
            q.enqueue(
                SpeechItem(text="long answer", kind="final", conversation_id="c", epoch=9)
            )
        )
        # Wait until worker entered synthesis.
        self.assertTrue(be.synth_entered.wait(timeout=2.0))
        # Scheduler finishes while synth still running.
        q.mark_speech_turn_complete(reason="scheduler_complete")
        # Drain must NOT resolve yet.
        fut = q._drain_futures[9]
        self.assertFalse(fut.done(), msg="drain resolved during synthesis")
        # Release synth + play.
        be.allow_synth.set()
        self.assertTrue(be.play_entered.wait(timeout=2.0))
        be.allow_play.set()
        reason = q.wait_turn_drain(epoch=9, timeout=5.0)
        self.assertEqual(reason, "complete")

    def test_mq_waits_until_playback_finishes(self) -> None:
        reset_tts(reason="phase2a1_mq")
        q = get_speech_queue()
        be = BarrierBackend()
        be.allow_synth.clear()
        be.allow_play.clear()
        q.backend = be
        q.start()

        finished_at = {"t": 0.0}
        play_done = threading.Event()

        def runner(item: QueueItem) -> dict[str, Any]:
            q.configure_turn(conversation_id="mq", epoch=1)
            q.enqueue(
                SpeechItem(
                    text="spoken reply",
                    kind="final",
                    conversation_id="mq",
                    epoch=1,
                )
            )
            q.mark_speech_turn_complete(reason="runner")
            return {"state": "Completed", "result_text": item.text}

        def waiter(item: QueueItem, cancel: threading.Event) -> str:
            result = wait_associated_speech(
                item,
                cancel,
                prompt_config={"tts": {"enabled": True}},
                timeout=10.0,
            )
            finished_at["t"] = time.time()
            play_done.set()
            return result

        mq = MessageQueue(
            turn_runner=runner,
            speech_waiter=waiter,
            max_pending=2,
            cancel_hooks=lambda _i: q.cancel(release_gate=True),
        )
        try:
            r = mq.enqueue("hello", execute_allowed=False)
            self.assertTrue(r["started"])
            self.assertTrue(be.synth_entered.wait(timeout=2.0))
            # MQ must still be busy while synth held.
            self.assertTrue(mq.snapshot()["busy"])
            self.assertFalse(play_done.is_set())
            be.allow_synth.set()
            self.assertTrue(be.play_entered.wait(timeout=2.0))
            self.assertFalse(play_done.is_set())
            t_play_release = time.time()
            be.allow_play.set()
            self.assertTrue(play_done.wait(timeout=5.0))
            self.assertGreaterEqual(finished_at["t"], t_play_release - 0.01)
            # Wait MQ idle
            deadline = time.time() + 3.0
            while time.time() < deadline and mq.snapshot()["has_work"]:
                time.sleep(0.02)
            self.assertFalse(mq.snapshot()["has_work"])
        finally:
            mq.shutdown(timeout=2.0)
            q.cancel(release_gate=True)


class CompactionAuditTests(unittest.TestCase):
    def test_str_message_inflates_vs_plain_parts(self) -> None:
        from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart

        from context.conversation_session import audit_token_estimate

        msgs = []
        for i in range(13):
            msgs.append(ModelRequest(parts=[UserPromptPart(content=f"user turn {i}")]))
            msgs.append(ModelResponse(parts=[TextPart(content=f"ack {i}")]))
        audit = audit_token_estimate(msgs, chars_per_token=4)
        self.assertEqual(audit["messages"], 26)
        self.assertGreater(audit["str_chars"], audit["plain_chars"])
        self.assertGreater(audit["inflation_ratio"], 1.0)


class UatDiagTests(unittest.TestCase):
    def test_disabled_by_default(self) -> None:
        import os

        from context.uat_diagnostics import reset_uat_diag_cache_for_tests, uat_diag_enabled

        os.environ.pop("VEGA_UAT_DIAG", None)
        reset_uat_diag_cache_for_tests()
        self.assertFalse(uat_diag_enabled())


if __name__ == "__main__":
    unittest.main()
