#!/usr/bin/env python3
"""VEGA 0.0.123: prove five FIFO audio completions with real Qwen3-TTS Ref B."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.pop("VEGA_TEST_MODE", None)
os.environ["VEGA_TTS"] = "1"

from context.message_queue import MessageQueue, QueueItem, wait_associated_speech
from context.tts_local import SpeechItem, get_speech_queue
from context.tts_qwen3 import make_tts_backend, qwen3_enabled, reset_qwen3_for_tests
from main import load_config

PHRASES = ["ping one.", "ping two.", "ping three.", "ping four.", "ping five."]


def main() -> int:
    reset_qwen3_for_tests()
    cfg = load_config().raw
    if not qwen3_enabled(cfg):
        print("FAIL qwen3 disabled")
        return 2
    be = make_tts_backend(
        prompt_config=cfg,
        voice="Samantha",
        rate=None,
        voice_en="Samantha",
        voice_es="Monica",
    )
    if type(be).__name__ != "Qwen3TtsBackend":
        print("FAIL unexpected backend", type(be).__name__)
        return 2

    q = get_speech_queue()
    q.backend = be
    q.start()

    order: list[str] = []
    speech_done: list[str] = []
    epoch_box = {"n": 0}
    hold = threading.Event()
    hold.clear()

    def runner(item: QueueItem) -> dict:
        if item.text == PHRASES[0]:
            hold.wait(timeout=5.0)
        epoch_box["n"] += 1
        epoch = epoch_box["n"]
        order.append(item.text)
        q.configure_turn(conversation_id="mq123", epoch=epoch)
        ok = q.enqueue(
            SpeechItem(
                text=item.text,
                kind="final",
                conversation_id="mq123",
                epoch=epoch,
            )
        )
        q.mark_speech_turn_complete(reason="mq123_verify")
        return {
            "state": "Completed" if ok else "Error",
            "result_text": item.text,
            "request_id": item.request_id,
            "epoch": epoch,
        }

    def waiter(item: QueueItem, cancel: threading.Event) -> str:
        result = wait_associated_speech(
            item, cancel, timeout=180.0, poll_s=0.05, arming_s=60.0
        )
        speech_done.append(item.request_id)
        return result

    mq = MessageQueue(
        turn_runner=runner,
        speech_waiter=waiter,
        max_pending=8,
        cancel_hooks=lambda _i: get_speech_queue().cancel(release_gate=True),
    )
    try:
        ids = []
        for phrase in PHRASES:
            r = mq.enqueue(phrase, execute_allowed=False)
            assert r["ok"], r
            ids.append(r["request_id"])
        hold.set()

        deadline = time.time() + 300.0
        while time.time() < deadline:
            if not mq.snapshot()["has_work"]:
                break
            time.sleep(0.1)
        else:
            print("FAIL timeout", mq.snapshot())
            return 1

        print(
            "RESULT",
            {
                "ids": ids,
                "order": order,
                "speech_done": speech_done,
                "backend": type(be).__name__,
            },
        )
        if order != PHRASES:
            print("FAIL order", order)
            return 1
        if speech_done != ids:
            print("FAIL speech_done", speech_done, "expected", ids)
            return 1
        print("PASS five FIFO Qwen3-TTS completions")
        return 0
    finally:
        mq.shutdown(timeout=3.0)
        reset_qwen3_for_tests()


if __name__ == "__main__":
    raise SystemExit(main())
