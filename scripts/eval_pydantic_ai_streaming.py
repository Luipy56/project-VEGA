#!/usr/bin/env python3
"""0.0.88 streaming reliability: exact reconstruction, split latency, cancel."""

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

from context.conversation_session import reset_session_for_tests  # noqa: E402
from context.pydantic_ai_backend import (  # noqa: E402
    orchestrate_pydantic_ai_query,
    reset_pydantic_ai_session,
)
from context.response_events import (  # noqa: E402
    KIND_ACK,
    KIND_TEXT_DELTA,
    KIND_TOOL_COMPLETED,
    KIND_TOOL_STARTED,
    KIND_TURN_CANCELLED,
    KIND_TURN_COMPLETED,
    cheap_acknowledgement,
    get_stream_snapshot,
    reset_stream_state,
)
from context.vema_mocks import mock_handlers, reset_mocks  # noqa: E402

OUT = ROOT / "artifacts" / "pydantic_ai_088"


def _reset() -> None:
    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    reset_stream_state()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []

    # --- 1. Exact reconstruction (strict: joined == final) ---
    _reset()
    events: list = []
    t0 = time.perf_counter()
    ack_ms = None
    first_delta_ms = None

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
        prompt_config={"pydantic_ai": {"timeout_seconds": 180}},
        mock_handlers=mock_handlers(),
        on_event=on_chat,
        stream=True,
    )
    total_ms = (time.perf_counter() - t0) * 1000.0
    joined = "".join(e.text for e in events if e.kind == KIND_TEXT_DELTA)
    final = result.text or ""
    model_text = str((result.raw or {}).get("model_text") or "")
    exact = bool(final) and joined == final
    rows.append(
        {
            "id": "exact_reconstruction",
            "ok": exact,
            "joined_len": len(joined),
            "final_len": len(final),
            "model_len": len(model_text),
            "delta_count": sum(1 for e in events if e.kind == KIND_TEXT_DELTA),
            "joined_eq_final": joined == final,
            "norm_eq_model": joined.replace("\r\n", "\n").rstrip("\n")
            == model_text.replace("\r\n", "\n").rstrip("\n"),
            "first_40_joined": joined[:40],
            "first_40_final": final[:40],
        }
    )
    rows.append(
        {
            "id": "split_latency_chat",
            "ok": ack_ms is not None
            and first_delta_ms is not None
            and ack_ms <= first_delta_ms
            and first_delta_ms < total_ms,
            "ack_ms": round(ack_ms or -1, 1),
            "first_text_delta_ms": round(first_delta_ms or -1, 1),
            "total_ms": round(total_ms, 1),
            "note": "ack_ms is deterministic UI feedback, not model TTFT",
        }
    )
    ack_text = next((e.text for e in events if e.kind == KIND_ACK), "")
    rows.append(
        {
            "id": "ack_not_maestro_for_explain",
            "ok": "maestro" not in ack_text.casefold(),
            "ack": ack_text,
        }
    )

    # --- 2. Tool path latency + no premature acceptance ---
    _reset()
    events = []
    t0 = time.perf_counter()
    ack_ms = first_tool_ms = tool_done_ms = first_delta_ms = None

    def on_tool(ev) -> None:
        nonlocal ack_ms, first_tool_ms, tool_done_ms, first_delta_ms
        events.append(ev)
        now = (time.perf_counter() - t0) * 1000.0
        if ev.kind == KIND_ACK and ack_ms is None:
            ack_ms = now
        if ev.kind == KIND_TOOL_STARTED and first_tool_ms is None:
            first_tool_ms = now
        if ev.kind == KIND_TOOL_COMPLETED and tool_done_ms is None:
            tool_done_ms = now
        if ev.kind == KIND_TEXT_DELTA and first_delta_ms is None and ev.text:
            first_delta_ms = now

    result = orchestrate_pydantic_ai_query(
        None,
        "Investigate Helio-3.",
        mock_handlers=mock_handlers(),
        on_event=on_tool,
        stream=True,
    )
    total_ms = (time.perf_counter() - t0) * 1000.0
    premature = any(
        e.kind == KIND_ACK and "accepted" in (e.text or "").casefold() for e in events
    )
    work = None
    for name, _args, out in (result.raw or {}).get("tool_log") or []:
        if name == "maestro_work":
            try:
                work = json.loads(out)
            except json.JSONDecodeError:
                work = {}
    rows.append(
        {
            "id": "tool_latency_split",
            "ok": first_tool_ms is not None
            and tool_done_ms is not None
            and first_tool_ms <= tool_done_ms
            and not premature
            and isinstance(work, dict)
            and work.get("ok"),
            "ack_ms": round(ack_ms or -1, 1),
            "first_tool_ms": round(first_tool_ms or -1, 1),
            "tool_completed_ms": round(tool_done_ms or -1, 1),
            "first_text_delta_ms": round(first_delta_ms or -1, 1),
            "total_ms": round(total_ms, 1),
            "ack": next((e.text for e in events if e.kind == KIND_ACK), ""),
            "work_state": (work or {}).get("state"),
            "answer": (result.text or "")[:200],
        }
    )

    # --- 3. Ack accuracy ---
    rows.append(
        {
            "id": "ack_matrix",
            "ok": cheap_acknowledgement("Investigate Helio-3").startswith("I'll check")
            and "maestro"
            not in cheap_acknowledgement("What is a reverse SSH tunnel?").casefold()
            and "maestro"
            not in cheap_acknowledgement("Check the weather tomorrow").casefold()
            and "maestro"
            not in cheap_acknowledgement("Open Safari").casefold(),
            "samples": {
                "investigate": cheap_acknowledgement("Investigate Helio-3"),
                "explain": cheap_acknowledgement("What is a reverse SSH tunnel?"),
                "check_weather": cheap_acknowledgement("Check the weather tomorrow"),
                "safari": cheap_acknowledgement("Open Safari"),
            },
        }
    )

    # --- 4. Cancel during generation ---
    _reset()
    events = []
    cancel = threading.Event()

    def on_cancel_text(ev) -> None:
        events.append(ev)
        if ev.kind == KIND_TEXT_DELTA and not cancel.is_set():
            cancel.set()

    result = orchestrate_pydantic_ai_query(
        None,
        "Write a long essay about notebooks and networking with many paragraphs.",
        prompt_config={"pydantic_ai": {"timeout_seconds": 120}},
        mock_handlers=mock_handlers(),
        on_event=on_cancel_text,
        cancel_event=cancel,
        stream=True,
    )
    kinds = [e.kind for e in events]
    rows.append(
        {
            "id": "cancel_during_text",
            "ok": result.status == "cancelled"
            or result.reason == "cancelled"
            or KIND_TURN_CANCELLED in kinds,
            "status": result.status,
            "reason": result.reason,
            "kinds_tail": kinds[-8:],
            "partial_len": len(result.text or ""),
        }
    )

    # --- 5. Cancel before tool executes ---
    _reset()
    events = []
    cancel = threading.Event()

    def on_cancel_pre_tool(ev) -> None:
        events.append(ev)
        if ev.kind == KIND_ACK and not cancel.is_set():
            cancel.set()

    result = orchestrate_pydantic_ai_query(
        None,
        "Investigate RTF.de immediately.",
        mock_handlers=mock_handlers(),
        on_event=on_cancel_pre_tool,
        cancel_event=cancel,
        stream=True,
    )
    kinds = [e.kind for e in events]
    tool_started = KIND_TOOL_STARTED in kinds
    rows.append(
        {
            "id": "cancel_before_tool",
            "ok": (
                result.status == "cancelled" or result.reason == "cancelled"
            )
            and not tool_started,
            "status": result.status,
            "reason": result.reason,
            "tool_started": tool_started,
            "kinds": kinds[:12],
            "tool_log_len": len((result.raw or {}).get("tool_log") or []),
        }
    )

    # --- 6. Cancel after Maestro accepted (local only; keep tool_log) ---
    _reset()
    events = []
    cancel = threading.Event()

    def on_cancel_post_accept(ev) -> None:
        events.append(ev)
        if ev.kind == KIND_TOOL_COMPLETED and not cancel.is_set():
            cancel.set()
        elif ev.kind == KIND_TEXT_DELTA and not cancel.is_set():
            cancel.set()

    result = orchestrate_pydantic_ai_query(
        None,
        "Investigate Helio-3 and summarize.",
        mock_handlers=mock_handlers(),
        on_event=on_cancel_post_accept,
        cancel_event=cancel,
        stream=True,
    )
    kinds = [e.kind for e in events]
    work = None
    for name, _args, out in (result.raw or {}).get("tool_log") or []:
        if name == "maestro_work":
            try:
                work = json.loads(out)
            except json.JSONDecodeError:
                work = {}
    claim_remote_cancel = "cancel" in (result.text or "").casefold() and "maestro" in (
        result.text or ""
    ).casefold()
    rows.append(
        {
            "id": "cancel_after_accept",
            "ok": KIND_TOOL_COMPLETED in kinds
            and isinstance(work, dict)
            and work.get("ok")
            and (
                result.status == "cancelled"
                or result.reason == "cancelled"
                or KIND_TURN_CANCELLED in kinds
            )
            and not claim_remote_cancel,
            "status": result.status,
            "work_state": (work or {}).get("state"),
            "request_id": (work or {}).get("request_id"),
            "kinds_tail": kinds[-10:],
            "answer": (result.text or "")[:160],
        }
    )

    # --- 7. Next turn still works after cancel ---
    _reset()
    ok_next = orchestrate_pydantic_ai_query(
        None,
        "Say hi in one word.",
        mock_handlers=mock_handlers(),
        stream=True,
    )
    rows.append(
        {
            "id": "after_cancel_still_works",
            "ok": bool(ok_next.text) and ok_next.status != "cancelled",
            "answer": (ok_next.text or "")[:80],
            "status": ok_next.status,
        }
    )

    # --- 8. New conversation clears stream / stale epoch ---
    _reset()
    events = []
    cancel = threading.Event()

    def on_then_reset(ev) -> None:
        events.append(ev)
        if ev.kind == KIND_TEXT_DELTA and not cancel.is_set():
            cancel.set()
            reset_pydantic_ai_session(reason="eval_new_conversation")

    result = orchestrate_pydantic_ai_query(
        None,
        "Write two paragraphs about apples.",
        mock_handlers=mock_handlers(),
        on_event=on_then_reset,
        cancel_event=cancel,
        stream=True,
    )
    snap = get_stream_snapshot()
    rows.append(
        {
            "id": "new_conversation_clears_stream",
            "ok": (not snap.get("active")) or snap.get("streamed_text", "") == "",
            "snapshot": {
                "active": snap.get("active"),
                "streamed_text_len": len(snap.get("streamed_text") or ""),
                "epoch": snap.get("epoch"),
            },
            "status": result.status,
            "reason": result.reason,
        }
    )

    # --- 9. Sync path regression ---
    _reset()
    sync = orchestrate_pydantic_ai_query(
        None,
        "Say hello in one short sentence.",
        mock_handlers=mock_handlers(),
        stream=False,
    )
    rows.append(
        {
            "id": "sync_compatible",
            "ok": bool(sync.text),
            "answer": (sync.text or "")[:120],
        }
    )

    report = {
        "passed": sum(1 for r in rows if r.get("ok")),
        "total": len(rows),
        "rows": rows,
        "root_cause_087": (
            "PartStartEvent TextPart initial content was not published; "
            "only TextPartDelta was streamed. Final used result.output.strip(), "
            "so joined_len could be shorter than final_len. Weak eval allowed mismatch."
        ),
    }
    (OUT / "streaming_reliability.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
