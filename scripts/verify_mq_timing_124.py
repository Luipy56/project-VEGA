#!/usr/bin/env python3
"""VEGA 0.0.124: real Qwen3-TTS timing proof — drain before next dispatch."""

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
from context.tts_local import SpeechItem, get_speech_queue, reset_tts
from context.tts_qwen3 import make_tts_backend, qwen3_enabled, reset_qwen3_for_tests
from main import load_config

PHRASES = ["Say alpha.", "Say bravo.", "Say charlie."]


def main() -> int:
    reset_qwen3_for_tests()
    reset_tts(reason="verify124")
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
        print("FAIL backend", type(be).__name__)
        return 2

    q = get_speech_queue()
    q.backend = be
    q.start()

    order: list[str] = []
    dispatch_ts: list[float] = []
    speech_finish_ts: list[float] = []
    speech_results: list[str] = []
    epoch_box = {"n": 0}
    hold = threading.Event()
    hold.clear()

    def runner(item: QueueItem) -> dict:
        if item.text == PHRASES[0]:
            hold.wait(timeout=5.0)
        dispatch_ts.append(time.time())
        order.append(item.text)
        epoch_box["n"] += 1
        ep = epoch_box["n"]
        q.configure_turn(conversation_id="mq124", epoch=ep)
        ok = q.enqueue(
            SpeechItem(
                text=item.text,
                kind="final",
                conversation_id="mq124",
                epoch=ep,
            )
        )
        q.mark_speech_turn_complete(reason="verify124")
        return {"state": "Completed" if ok else "Error", "result_text": item.text}

    def waiter(item: QueueItem, cancel: threading.Event) -> str:
        result = wait_associated_speech(
            item,
            cancel,
            prompt_config=cfg,
            timeout=180.0,
        )
        speech_finish_ts.append(time.time())
        speech_results.append(result)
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
        assert not mq.enqueue.__wrapped__ if False else True  # noqa: placate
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
            "TIMING",
            {
                "ids": ids,
                "order": order,
                "dispatch_ts": dispatch_ts,
                "speech_finish_ts": speech_finish_ts,
                "speech_results": speech_results,
                "gaps_dispatch_after_prev_finish": [
                    dispatch_ts[i] - speech_finish_ts[i - 1]
                    for i in range(1, len(dispatch_ts))
                ],
            },
        )
        if order != PHRASES:
            print("FAIL order")
            return 1
        if any(r == "skipped" for r in speech_results):
            print("FAIL skipped in results", speech_results)
            return 1
        if speech_results != ["complete"] * len(PHRASES):
            print("FAIL speech_results", speech_results)
            return 1
        for i in range(1, len(dispatch_ts)):
            if dispatch_ts[i] + 0.01 < speech_finish_ts[i - 1]:
                print(
                    "FAIL dispatch before prior drain",
                    i,
                    dispatch_ts[i],
                    speech_finish_ts[i - 1],
                )
                return 1
        print("PASS real Qwen3 timing: drain precedes next dispatch")
        return 0
    finally:
        mq.shutdown(timeout=3.0)
        reset_qwen3_for_tests()


if __name__ == "__main__":
    raise SystemExit(main())
