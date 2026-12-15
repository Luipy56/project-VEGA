#!/usr/bin/env python3
"""Headless VEGA 0.0.122 Message Queue verification.

Default: FakeSpeech-style wait (fast). Set VEGA_MQ_REAL_TTS=1 to wait on the
live SpeechQueue after a tiny Qwen3 speak (requires config.local / Aqua host).
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from context.message_queue import MessageQueue, QueueItem, wait_associated_speech


def main() -> int:
    real = os.environ.get("VEGA_MQ_REAL_TTS", "").strip() in {"1", "true", "yes"}
    order: list[str] = []
    hold = threading.Event()
    hold.set()
    speaking = {"on": False}
    allow_finish = threading.Event()
    if not real:
        allow_finish.set()

    def runner(item: QueueItem) -> dict:
        order.append(item.text)
        if real:
            try:
                os.environ.pop("VEGA_TEST_MODE", None)
                from main import load_config
                from context.tts_local import SpeechItem, get_speech_queue
                from context.tts_qwen3 import make_tts_backend, qwen3_enabled

                cfg = load_config().raw
                if not qwen3_enabled(cfg):
                    raise RuntimeError("qwen3 disabled")
                be = make_tts_backend(cfg)
                if type(be).__name__ in {"FakeSpeech", "MacSayBackend", "RvcBackend"}:
                    raise RuntimeError(f"unexpected backend {type(be).__name__}")
                q = get_speech_queue()
                q.configure_turn(conversation_id="mq122", epoch=int(item.epoch))
                q.enqueue(
                    SpeechItem(
                        text=f"Queue check {item.text}.",
                        kind="final",
                        conversation_id="mq122",
                        epoch=int(item.epoch),
                    )
                )
                q.mark_speech_turn_complete(reason="verify")
            except Exception as exc:
                return {"state": "Error", "result_text": str(exc)}
        else:
            speaking["on"] = True
            while not hold.is_set():
                time.sleep(0.01)
            time.sleep(0.05)
            speaking["on"] = False
        return {"state": "Completed", "result_text": f"ok:{item.text}"}

    def waiter(item: QueueItem, cancel: threading.Event) -> str:
        # Keep first turn active until the second request is enqueued.
        if item.text == "first":
            deadline = time.time() + 10.0
            while time.time() < deadline and not allow_finish.is_set():
                if cancel.is_set():
                    return "canceled"
                time.sleep(0.02)
        if real:
            return wait_associated_speech(item, cancel, timeout=120.0, arming_s=45.0)
        deadline = time.time() + 2.0
        while time.time() < deadline:
            if cancel.is_set():
                return "canceled"
            if not speaking["on"]:
                return "complete"
            time.sleep(0.01)
        return "timeout"

    mq = MessageQueue(turn_runner=runner, speech_waiter=waiter, max_pending=8)
    try:
        hold.clear()
        a = mq.enqueue("first", execute_allowed=False)
        assert a["ok"] and a["started"]
        deadline = time.time() + 5.0
        while time.time() < deadline and "first" not in order:
            time.sleep(0.01)
        assert "first" in order, "first turn did not start"
        # Ensure worker is in speech wait before second enqueue.
        deadline = time.time() + 5.0
        while time.time() < deadline:
            snap = mq.snapshot()
            if snap.get("busy") and snap.get("pending_count", 0) == 0:
                if snap.get("active") and snap["active"].get("text") == "first":
                    # Give waiter a moment to enter.
                    time.sleep(0.05)
                    break
            time.sleep(0.01)
        b = mq.enqueue("second", execute_allowed=False)
        assert b["ok"], b
        assert not b["started"], b
        assert mq.snapshot()["pending_count"] == 1
        allow_finish.set()
        hold.set()
        deadline = time.time() + (180.0 if real else 5.0)
        while time.time() < deadline:
            snap = mq.snapshot()
            if not snap["busy"] and snap["pending_count"] == 0:
                break
            time.sleep(0.05)
        else:
            print("FAIL timeout", mq.snapshot())
            return 1
        assert order == ["first", "second"], order
        print("PASS mq.verify", {"order": order, "real_tts": real})
        return 0
    finally:
        allow_finish.set()
        hold.set()
        mq.shutdown(timeout=2.0)


if __name__ == "__main__":
    raise SystemExit(main())
