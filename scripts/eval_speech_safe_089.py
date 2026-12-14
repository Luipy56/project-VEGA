#!/usr/bin/env python3
"""0.0.89 speech-safe streaming eval (mocked VEMA; TTS off by default)."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["VEGA_VEMA_MOCK"] = "1"
os.environ.pop("VEGA_TEST_MODE", None)
os.environ["VEGA_TTS"] = "0"

from context.conversation_session import reset_session_for_tests  # noqa: E402
from context.pydantic_ai_backend import (  # noqa: E402
    orchestrate_pydantic_ai_query,
    reset_pydantic_ai_session,
)
from context.response_events import (  # noqa: E402
    KIND_ACK,
    KIND_SPEECH_CHUNK,
    KIND_TEXT_DELTA,
    KIND_TOOL_COMPLETED,
    KIND_TOOL_STARTED,
    cheap_acknowledgement,
    reset_stream_state,
)
from context.speech_safe import strip_for_speech  # noqa: E402
from context.tts_local import SpeechItem, SpeechQueue, reset_tts  # noqa: E402
from context.vema_mocks import mock_handlers, reset_mocks  # noqa: E402

OUT = ROOT / "artifacts" / "pydantic_ai_089"


class FakeBackend:
    name = "fake"

    def __init__(self) -> None:
        self.spoken: list[str] = []

    def available(self) -> bool:
        return True

    def speak(self, text: str, *, cancel_event=None) -> bool:
        if cancel_event is not None and cancel_event.is_set():
            return False
        self.spoken.append(text)
        time.sleep(0.005)
        return True

    def stop(self) -> None:
        return None


def _reset() -> None:
    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    reset_stream_state()
    reset_tts(reason="eval")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []

    # 1) Display equals model output under FinalResult gating
    _reset()
    events = []
    t0 = time.perf_counter()
    ack_ms = first_delta_ms = None

    def on_chat(ev) -> None:
        nonlocal ack_ms, first_delta_ms
        events.append(ev)
        now = (time.perf_counter() - t0) * 1000.0
        if ev.kind == KIND_ACK and ack_ms is None and ev.text:
            ack_ms = now
        if ev.kind == KIND_TEXT_DELTA and first_delta_ms is None and ev.text:
            first_delta_ms = now

    result = orchestrate_pydantic_ai_query(
        None,
        "In three short paragraphs, explain what a reverse SSH tunnel is for a notebook.",
        prompt_config={"pydantic_ai": {"timeout_seconds": 180}, "tts": {"enabled": False}},
        mock_handlers=mock_handlers(),
        on_event=on_chat,
        stream=True,
    )
    total_ms = (time.perf_counter() - t0) * 1000.0
    joined = "".join(e.text for e in events if e.kind == KIND_TEXT_DELTA)
    model = str((result.raw or {}).get("model_text") or "")
    display = str((result.raw or {}).get("display_text") or result.text or "")
    rows.append(
        {
            "id": "display_matches_model_output",
            "ok": bool(display)
            and display.replace("\r\n", "\n").rstrip("\n")
            == model.replace("\r\n", "\n").rstrip("\n"),
            "display_len": len(display),
            "model_len": len(model),
            "joined_len": len(joined),
            "joined_eq_display": joined == display,
            "root_cause_088_note": (
                "0.0.88 concatenated every TextPart before FinalResult gating; "
                "result.output is the graph final answer. They can diverge."
            ),
        }
    )
    rows.append(
        {
            "id": "split_latency",
            "ok": ack_ms is not None and first_delta_ms is not None and ack_ms <= first_delta_ms,
            "ack_ms": round(ack_ms or -1, 1),
            "first_safe_text_ms": round(first_delta_ms or -1, 1),
            "total_ms": round(total_ms, 1),
            "note": "ack_ms is not model TTFT; first_safe_text is FinalResult-gated",
        }
    )

    # 2) Tool path: no speech chunks of tool JSON; text only after tools
    _reset()
    events = []
    result = orchestrate_pydantic_ai_query(
        None,
        "Investigate Helio-3.",
        mock_handlers=mock_handlers(),
        on_event=events.append,
        stream=True,
        prompt_config={"tts": {"enabled": False}},
    )
    kinds = [e.kind for e in events]
    text_before_tool = []
    seen_tool = False
    for e in events:
        if e.kind == KIND_TOOL_STARTED:
            seen_tool = True
        if e.kind == KIND_TEXT_DELTA and not seen_tool:
            text_before_tool.append(e.text)
    low = (result.text or "").casefold()
    rows.append(
        {
            "id": "tool_no_provisional_text_deltas",
            "ok": not text_before_tool and KIND_TOOL_STARTED in kinds and KIND_TOOL_COMPLETED in kinds,
            "pre_tool_text": "".join(text_before_tool),
            "answer": (result.text or "")[:160],
            "no_fabricated_findings": "fusion" not in low and "isotope" not in low,
        }
    )

    # 3) Speech queue: ordered, nonduplicated, cancel + epoch
    backend = FakeBackend()
    q = SpeechQueue(backend=backend)  # type: ignore[arg-type]
    q.configure_turn(conversation_id="c", epoch=5)
    q.enqueue(SpeechItem("First sentence.", kind="fragment", conversation_id="c", epoch=5))
    q.enqueue(SpeechItem("First sentence.", kind="fragment", conversation_id="c", epoch=5))
    q.enqueue(SpeechItem("Second sentence.", kind="fragment", conversation_id="c", epoch=5))
    deadline = time.time() + 2
    while time.time() < deadline and len(backend.spoken) < 2:
        time.sleep(0.01)
    q.cancel()
    q.new_conversation(conversation_id="c2", epoch=6)
    q.enqueue(SpeechItem("New conversation.", kind="final", conversation_id="c2", epoch=6))
    deadline = time.time() + 2
    while time.time() < deadline and "New conversation." not in backend.spoken:
        time.sleep(0.01)
    rows.append(
        {
            "id": "speech_queue_order_cancel_epoch",
            "ok": backend.spoken[:2] == ["First sentence.", "Second sentence."]
            and "New conversation." in backend.spoken,
            "spoken": backend.spoken,
        }
    )

    # 4) Adaptive ack: slow path speaks cheap ack once (fake clock via grace)
    os.environ["VEGA_TTS"] = "1"
    _reset()
    from context.speech_scheduler import SpeechScheduler, TTSConfig
    from context.tts_local import get_speech_queue

    backend = FakeBackend()
    q = get_speech_queue()
    q.backend = backend  # type: ignore[assignment]
    q.reset(reason="eval")
    sched = SpeechScheduler(
        user_text="Investigate Helio-3.",
        conversation_id="c",
        turn_id="t",
        epoch=1,
        cfg=TTSConfig(enabled=True, grace_ms=50),
        queue=q,
    )
    time.sleep(0.2)
    # still no final answer → ack should have been spoken
    deadline = time.time() + 2
    while time.time() < deadline and not backend.spoken:
        time.sleep(0.01)
    ack = cheap_acknowledgement("Investigate Helio-3.")
    rows.append(
        {
            "id": "slow_path_deterministic_ack",
            "ok": bool(backend.spoken) and backend.spoken[0] == strip_for_speech(ack),
            "spoken": list(backend.spoken),
            "expected_ack": ack,
        }
    )
    sched.cancel()
    os.environ["VEGA_TTS"] = "0"

    # 5) Fast path: complete inside grace → no ack filler
    os.environ["VEGA_TTS"] = "1"
    _reset()
    backend = FakeBackend()
    q = get_speech_queue()
    q.backend = backend  # type: ignore[assignment]
    q.reset(reason="eval")
    sched = SpeechScheduler(
        user_text="Say hi.",
        conversation_id="c",
        turn_id="t",
        epoch=2,
        cfg=TTSConfig(enabled=True, grace_ms=2000),
        queue=q,
    )
    sched.safe.on_final_result_marker()
    sched.on_text_chunk("Hello there.", authorized_final=True)
    sched.complete(model_output="Hello there.")
    time.sleep(0.15)
    rows.append(
        {
            "id": "fast_path_skips_ack",
            "ok": "Maestro" not in " ".join(backend.spoken)
            and any("Hello" in s for s in backend.spoken),
            "spoken": list(backend.spoken),
        }
    )
    sched.cancel()
    os.environ["VEGA_TTS"] = "0"

    report = {
        "passed": sum(1 for r in rows if r.get("ok")),
        "total": len(rows),
        "rows": rows,
        "contract": {
            "display_text": "FinalResult-gated assistant text for UI",
            "spoken_text": "Sentence fragments authorized for TTS only",
            "model_text": "result.output graph final",
            "never_spoken": ["thinking", "tool payloads", "provisional pre-FinalResult text"],
        },
    }
    (OUT / "speech_safe.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
