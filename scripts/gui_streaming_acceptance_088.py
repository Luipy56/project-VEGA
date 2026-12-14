#!/usr/bin/env python3
"""Minimal GUI acceptance without mascot: poll stream snapshot like ui_assets/app.js."""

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
from context.response_events import get_stream_snapshot, reset_stream_state  # noqa: E402
from context.vema_mocks import mock_handlers, reset_mocks  # noqa: E402

OUT = ROOT / "artifacts" / "pydantic_ai_088"


def _reset() -> None:
    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    reset_stream_state()


def _poll_during(query: str, *, cancel_after_chars: int | None = None) -> dict:
    _reset()
    polls: list[dict] = []
    cancel = threading.Event()
    result_box: dict = {}

    def worker() -> None:
        result_box["result"] = orchestrate_pydantic_ai_query(
            None,
            query,
            mock_handlers=mock_handlers(),
            cancel_event=cancel,
            stream=True,
            prompt_config={"pydantic_ai": {"timeout_seconds": 180}},
        )

    th = threading.Thread(target=worker, daemon=True)
    th.start()
    saw_ack = False
    saw_growth = False
    prev_len = 0
    deadline = time.time() + 180
    while th.is_alive() and time.time() < deadline:
        snap = get_stream_snapshot()
        text = snap.get("streamed_text") or ""
        polls.append(
            {
                "t_ms": round((time.time()) * 1000) % 1_000_000,
                "phase": snap.get("phase"),
                "ack": snap.get("ack") or "",
                "text_len": len(text),
                "tool": snap.get("tool") or "",
                "tool_status": snap.get("tool_status") or "",
                "active": snap.get("active"),
            }
        )
        if snap.get("ack"):
            saw_ack = True
        if len(text) > prev_len:
            saw_growth = True
            prev_len = len(text)
        if cancel_after_chars is not None and len(text) >= cancel_after_chars:
            cancel.set()
        time.sleep(0.05)
    th.join(timeout=30)
    result = result_box.get("result")
    final_snap = get_stream_snapshot()
    final_text = (result.text if result is not None else "") or ""
    return {
        "saw_ack": saw_ack,
        "saw_incremental_growth": saw_growth,
        "poll_count": len(polls),
        "phases": sorted({p["phase"] for p in polls if p.get("phase")}),
        "final_len": len(final_text),
        "final_matches_snapshot": final_text == (final_snap.get("streamed_text") or final_text),
        "status": getattr(result, "status", None),
        "reason": getattr(result, "reason", None),
        "tool_seen": any(p.get("tool") for p in polls),
        "cancelled_phase": any(p.get("phase") == "cancelled" for p in polls)
        or getattr(result, "status", "") == "cancelled",
        "sample_polls": polls[:8] + polls[-4:],
        "answer_head": final_text[:160],
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []

    chat = _poll_during(
        "In two short paragraphs, explain what a reverse SSH tunnel is."
    )
    rows.append(
        {
            "id": "gui_chat_feedback",
            "ok": chat["saw_ack"]
            and chat["saw_incremental_growth"]
            and chat["final_len"] > 0
            and chat["status"] != "cancelled",
            **{k: v for k, v in chat.items() if k != "sample_polls"},
            "sample_polls": chat["sample_polls"],
        }
    )

    tool = _poll_during("Investigate Helio-3.")
    rows.append(
        {
            "id": "gui_tool_status",
            "ok": tool["saw_ack"] and tool["tool_seen"] and tool["final_len"] > 0,
            **{k: v for k, v in tool.items() if k != "sample_polls"},
            "sample_polls": tool["sample_polls"],
        }
    )

    cancel = _poll_during(
        "Write a long essay about apples with many paragraphs.",
        cancel_after_chars=20,
    )
    rows.append(
        {
            "id": "gui_cancel_state",
            "ok": cancel["cancelled_phase"] or cancel["status"] == "cancelled",
            **{k: v for k, v in cancel.items() if k != "sample_polls"},
            "sample_polls": cancel["sample_polls"],
        }
    )

    report = {
        "passed": sum(1 for r in rows if r.get("ok")),
        "total": len(rows),
        "rows": rows,
        "note": "Polls get_stream_snapshot the same way main.get_orch_progress merges stream fields for the GUI.",
    }
    (OUT / "gui_acceptance.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
