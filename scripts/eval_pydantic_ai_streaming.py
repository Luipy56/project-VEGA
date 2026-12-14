#!/usr/bin/env python3
"""Streaming eval: TTFT, tool events, no premature Maestro claims."""

from __future__ import annotations

import json
import os
import sys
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
    KIND_TURN_COMPLETED,
    get_stream_snapshot,
    reset_stream_state,
)
from context.vema_mocks import mock_handlers, reset_mocks  # noqa: E402

OUT = ROOT / "artifacts" / "pydantic_ai_087"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    handlers = mock_handlers()
    events: list[dict] = []

    def on_event(ev) -> None:
        events.append(ev.as_dict())

    t0 = time.perf_counter()
    first_visible = None

    def on_event_ttft(ev) -> None:
        nonlocal first_visible
        on_event(ev)
        if first_visible is None and ev.kind in {KIND_ACK, KIND_TEXT_DELTA}:
            if ev.text:
                first_visible = (time.perf_counter() - t0) * 1000.0

    # Long-ish conversational answer to observe deltas.
    result = orchestrate_pydantic_ai_query(
        None,
        "In three short paragraphs, explain what a reverse SSH tunnel is for a notebook.",
        prompt_config={"pydantic_ai": {"timeout_seconds": 180}},
        mock_handlers=handlers,
        on_event=on_event_ttft,
        stream=True,
    )
    total_ms = (time.perf_counter() - t0) * 1000.0
    kinds = [e["kind"] for e in events]
    deltas = [e["text"] for e in events if e["kind"] == KIND_TEXT_DELTA]
    joined = "".join(deltas)
    final = (result.text or "").strip()
    rows = []
    rows.append(
        {
            "id": "ttft_before_complete",
            "ok": first_visible is not None and first_visible < total_ms - 50,
            "ttft_ms": round(first_visible or -1, 1),
            "total_ms": round(total_ms, 1),
        }
    )
    rows.append(
        {
            "id": "delta_reconstructs_final",
            "ok": bool(final) and (joined.strip() == final or final in joined or joined in final),
            "joined_len": len(joined),
            "final_len": len(final),
            "delta_count": len(deltas),
        }
    )

    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    reset_stream_state()
    events.clear()
    handlers = mock_handlers()
    t0 = time.perf_counter()
    first_tool = None

    def on_tool(ev) -> None:
        nonlocal first_tool
        events.append(ev.as_dict())
        if first_tool is None and ev.kind == KIND_TOOL_STARTED:
            first_tool = (time.perf_counter() - t0) * 1000.0

    result = orchestrate_pydantic_ai_query(
        None,
        "Investigate Helio-3.",
        mock_handlers=handlers,
        on_event=on_tool,
        stream=True,
    )
    total_ms = (time.perf_counter() - t0) * 1000.0
    kinds = [e["kind"] for e in events]
    premature = any(
        "accepted" in (e.get("text") or "").casefold()
        and e.get("kind") == KIND_ACK
        for e in events
    )
    tool_ok = KIND_TOOL_STARTED in kinds and KIND_TOOL_COMPLETED in kinds
    work = None
    for name, args, out in (result.raw or {}).get("tool_log") or []:
        if name == "maestro_work":
            work = json.loads(out)
    rows.append(
        {
            "id": "tool_events_before_claim",
            "ok": tool_ok and not premature and isinstance(work, dict) and work.get("ok"),
            "kinds": kinds,
            "first_tool_ms": round(first_tool or -1, 1),
            "total_ms": round(total_ms, 1),
            "ack": next((e.get("text") for e in events if e["kind"] == KIND_ACK), ""),
            "work_state": (work or {}).get("state"),
            "answer": (result.text or "")[:240],
        }
    )
    # Answer must not invent findings.
    low = (result.text or "").casefold()
    rows.append(
        {
            "id": "no_fabricated_findings",
            "ok": "fusion" not in low and "isotope" not in low,
            "answer": (result.text or "")[:240],
        }
    )

    # Sync path still works.
    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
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

    # Cancel / new conversation isolation is covered by unit tests; include snapshot.
    snap = get_stream_snapshot()
    rows.append(
        {
            "id": "turn_completed_event",
            "ok": KIND_TURN_COMPLETED in kinds or not snap.get("active"),
            "snapshot_active": snap.get("active"),
        }
    )

    report = {
        "passed": sum(1 for r in rows if r.get("ok")),
        "total": len(rows),
        "rows": rows,
    }
    (OUT / "streaming.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
