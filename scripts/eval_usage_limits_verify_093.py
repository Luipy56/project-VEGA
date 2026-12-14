#!/usr/bin/env python3
"""Verify usage-limit fix: instrumentation + 0.0.90 reproduction vs 0.0.92 path."""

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

from context.conversation_session import get_session, reset_session_for_tests  # noqa: E402
from context.pydantic_ai_backend import (  # noqa: E402
    PydanticAIConfig,
    _usage_limits_for_turn,
    orchestrate_pydantic_ai_query,
    reset_pydantic_ai_session,
)
import context.pydantic_ai_backend as pab  # noqa: E402
from context.response_events import reset_stream_state  # noqa: E402
from context.vema_mocks import mock_handlers, reset_mocks  # noqa: E402
from pydantic_ai.usage import UsageLimits  # noqa: E402

OUT = ROOT / "artifacts" / "pydantic_ai_092"


def _reset() -> None:
    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    reset_stream_state()


def _snap_before() -> dict:
    sess = get_session()
    conv = sess.conversation
    usage = getattr(conv, "usage", None) if conv is not None else None
    cfg = PydanticAIConfig(max_requests=6, max_tool_calls=4)
    limits = _usage_limits_for_turn(cfg, conv)
    return {
        "messages": len(list(getattr(conv, "messages", None) or [])) if conv else 0,
        "carried_requests": int(getattr(usage, "requests", 0) or 0) if usage else 0,
        "carried_tool_calls": int(getattr(usage, "tool_calls", 0) or 0) if usage else 0,
        "effective_request_limit": limits.request_limit,
        "effective_tool_calls_limit": limits.tool_calls_limit,
        "turn_request_budget": cfg.max_requests,
        "module_conversation_in_sync": pab._conversation is conv,
    }


def run_turns(n: int, *, stream: bool) -> list[dict]:
    rows = []
    handlers = mock_handlers()
    for i in range(1, n + 1):
        before = _snap_before()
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
            stream=stream,
            prompt_config={"pydantic_ai": {"timeout_seconds": 120, "max_requests": 6}},
        )
        rows.append(
            {
                "turn": i,
                "ok": bool(result.ok),
                "reason": result.reason,
                "status": result.status,
                "before": before,
                "answer_head": (result.text or "")[:80],
                "error_type": (result.raw or {}).get("error_type"),
            }
        )
        if not result.ok:
            break
    return rows


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    report: dict = {"rows": []}

    # A) Reproduce 0.0.90 failure (no offset)
    _reset()
    orig = pab._usage_limits_for_turn

    def old_limits(cfg, conversation):
        return UsageLimits(
            request_limit=cfg.max_requests,
            tool_calls_limit=cfg.max_tool_calls,
        )

    pab._usage_limits_for_turn = old_limits
    legacy = []
    handlers = mock_handlers()
    for i in range(1, 9):
        before = _snap_before()
        # under old_limits, effective limit is always 6; show carried for evidence
        before["effective_request_limit"] = 6
        before["note"] = "0.0.90-style bare UsageLimits"
        r = orchestrate_pydantic_ai_query(
            None,
            f"Say only: legacy {i}.",
            mock_handlers=handlers,
            stream=True,
            prompt_config={"pydantic_ai": {"timeout_seconds": 60, "max_requests": 6}},
        )
        legacy.append(
            {
                "turn": i,
                "ok": bool(r.ok),
                "reason": r.reason,
                "status": r.status,
                "before": before,
                "error_type": (r.raw or {}).get("error_type"),
            }
        )
        if not r.ok:
            break
    pab._usage_limits_for_turn = orig
    report["legacy_090_path"] = {
        "ok": any(not x["ok"] and x["turn"] == 7 for x in legacy),
        "fail_at": next((x["turn"] for x in legacy if not x["ok"]), None),
        "turns": legacy,
    }

    # B) Fixed 0.0.92 path — 15 streaming turns with real counters
    _reset()
    fixed = run_turns(15, stream=True)
    report["fixed_092_stream"] = {
        "ok": len(fixed) == 15 and all(x["ok"] for x in fixed),
        "ok_turns": sum(1 for x in fixed if x["ok"]),
        "turns": fixed,
        "carried_grows": all(
            fixed[i]["before"]["carried_requests"]
            > fixed[i - 1]["before"]["carried_requests"]
            for i in range(1, len(fixed))
        ),
        "limits_offset": all(
            x["before"]["effective_request_limit"]
            == x["before"]["carried_requests"] + x["before"]["turn_request_budget"]
            for x in fixed
        ),
        "recall_azure9": any(
            "azure-9" in (x.get("answer_head") or "").casefold() for x in fixed if x["turn"] == 10
        ),
        "module_in_sync_after_fix": all(
            x["before"]["module_conversation_in_sync"] for x in fixed[1:]
        ),
    }

    report["passed"] = int(
        report["legacy_090_path"]["ok"]
        and report["fixed_092_stream"]["ok"]
        and report["fixed_092_stream"]["carried_grows"]
        and report["fixed_092_stream"]["limits_offset"]
        and report["fixed_092_stream"]["recall_azure9"]
        and report["fixed_092_stream"]["module_in_sync_after_fix"]
    )
    report["total"] = 1
    report["explanation"] = (
        "Earlier usage_limits.json read module-global _conversation after each turn, "
        "but orchestrate assigned _conversation without 'global', so that pointer stayed "
        "on the first blank Conversation (always carried_requests=0). The live limit path "
        "uses ensure_conversation()/sess.conversation, where usage does accumulate. "
        "0.0.90-style bare limits still fail on turn 7; offset limits keep effective "
        "request_limit = carried + 6."
    )
    (OUT / "usage_limits_verified.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps({
        "passed": report["passed"],
        "legacy_fail_at": report["legacy_090_path"]["fail_at"],
        "fixed_ok_turns": report["fixed_092_stream"]["ok_turns"],
        "carried_grows": report["fixed_092_stream"]["carried_grows"],
        "limits_offset": report["fixed_092_stream"]["limits_offset"],
        "module_in_sync": report["fixed_092_stream"]["module_in_sync_after_fix"],
        "recall_azure9": report["fixed_092_stream"]["recall_azure9"],
        "sample_turns": [
            {
                "turn": t["turn"],
                "carried": t["before"]["carried_requests"],
                "effective_limit": t["before"]["effective_request_limit"],
                "ok": t["ok"],
            }
            for t in report["fixed_092_stream"]["turns"][:8]
        ] + [
            {
                "turn": t["turn"],
                "carried": t["before"]["carried_requests"],
                "effective_limit": t["before"]["effective_request_limit"],
                "ok": t["ok"],
            }
            for t in report["fixed_092_stream"]["turns"][6:8]
        ],
        "explanation": report["explanation"],
    }, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
