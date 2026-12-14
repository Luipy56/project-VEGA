#!/usr/bin/env python3
"""0.0.92: 15-turn conversation must not trip cumulative request_limit."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["VEGA_VEMA_MOCK"] = "1"
os.environ.pop("VEGA_TEST_MODE", None)
os.environ["VEGA_TTS"] = "0"

from context.conversation_session import reset_session_for_tests  # noqa: E402
from context.pydantic_ai_backend import (  # noqa: E402
    _carried_usage_counts,
    orchestrate_pydantic_ai_query,
    reset_pydantic_ai_session,
)
from context.response_events import reset_stream_state  # noqa: E402
from context.vema_mocks import mock_handlers, reset_mocks  # noqa: E402

OUT = ROOT / "artifacts" / "pydantic_ai_092"


def _reset() -> None:
    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    reset_stream_state()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []

    # --- 15 consecutive turns on one conversation (streaming) ---
    _reset()
    handlers = mock_handlers()
    ok_turns = 0
    fail_at = None
    last_text = ""
    cid = ""
    usage_trace = []
    for i in range(1, 16):
        # Keep continuity checkable: later turns refer to an early fact.
        if i == 1:
            q = "Remember the codeword is azure-9. Reply with one short sentence."
        elif i == 10:
            q = "What codeword did I ask you to remember? One short sentence."
        else:
            q = f"Say only: turn {i} ok."
        result = orchestrate_pydantic_ai_query(
            None,
            q,
            mock_handlers=handlers,
            stream=True,
            prompt_config={"pydantic_ai": {"timeout_seconds": 120, "max_requests": 6}},
        )
        from context.pydantic_ai_backend import _conversation

        carried = _carried_usage_counts(_conversation)
        usage_trace.append(
            {
                "turn": i,
                "ok": bool(result.ok),
                "status": result.status,
                "reason": result.reason,
                "carried_requests": carried[0],
                "elapsed_ms": round(result.elapsed_ms, 1),
                "answer_head": (result.text or "")[:80],
            }
        )
        if not result.ok or result.reason == "usage_limit" or "request_limit" in (
            result.reason or ""
        ):
            fail_at = i
            break
        ok_turns += 1
        last_text = result.text or ""
        cid = str((result.raw or {}).get("conversation_id") or cid)

    recall_ok = "azure-9" in last_text.casefold() or any(
        "azure-9" in (t.get("answer_head") or "").casefold() for t in usage_trace
    )
    # Explicit recall check on turn 10 result
    turn10 = next((t for t in usage_trace if t["turn"] == 10), None)
    if turn10:
        recall_ok = "azure-9" in (turn10.get("answer_head") or "").casefold()

    rows.append(
        {
            "id": "fifteen_turn_stream_conversation",
            "ok": ok_turns == 15 and fail_at is None,
            "ok_turns": ok_turns,
            "fail_at": fail_at,
            "conversation_id": cid,
            "recall_azure9": recall_ok,
            "usage_trace": usage_trace,
            "why_tests_missed": (
                "Prior helpers used message_history= (usage starts at 0) or fewer "
                "than 7 turns; production GUI uses conversation= which carries usage."
            ),
        }
    )

    # --- Non-streaming path also survives >6 turns ---
    _reset()
    handlers = mock_handlers()
    ok_sync = 0
    for i in range(1, 9):
        result = orchestrate_pydantic_ai_query(
            None,
            f"Reply with only: sync {i}.",
            mock_handlers=handlers,
            stream=False,
            prompt_config={"pydantic_ai": {"timeout_seconds": 120, "max_requests": 6}},
        )
        if not result.ok:
            break
        ok_sync += 1
    rows.append(
        {
            "id": "eight_turn_sync_conversation",
            "ok": ok_sync == 8,
            "ok_turns": ok_sync,
        }
    )

    # --- Tool-call per-run safety still trips on a tight budget ---
    _reset()
    # Use a tiny tool budget; Helio-3 should need one maestro_work call and still succeed
    # with normal budget. For loop protection, force max_tool_calls=0 via offset logic:
    # a successful single-tool turn with max_tool_calls=1 should still work.
    result = orchestrate_pydantic_ai_query(
        None,
        "Investigate Helio-3.",
        mock_handlers=mock_handlers(),
        stream=True,
        prompt_config={
            "pydantic_ai": {
                "timeout_seconds": 120,
                "max_requests": 6,
                "max_tool_calls": 1,
            }
        },
    )
    rows.append(
        {
            "id": "tool_turn_within_per_run_budget",
            "ok": bool(result.ok) and "req_gui_001" in (result.text or ""),
            "answer": (result.text or "")[:160],
            "status": result.status,
        }
    )

    report = {
        "passed": sum(1 for r in rows if r.get("ok")),
        "total": len(rows),
        "rows": rows,
        "root_cause": (
            "UsageLimits.request_limit is checked against Conversation.usage when "
            "conversation= is passed, so limit N was cumulative across the chat. "
            "Fix: request_limit = carried_requests + per_turn_budget."
        ),
    }
    (OUT / "usage_limits.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
