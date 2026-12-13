#!/usr/bin/env python3
"""E2E: real orchestrate path, compaction, two request ids, Helio-3 prompt check."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("VEGA_VEMA_MOCK", "1")
# Leave VEGA_TEST_MODE unset so compaction can summarize dropped chat.

from context.conversation_session import get_session, reset_session_for_tests  # noqa: E402
from context.pydantic_ai_backend import (  # noqa: E402
    ledger_for,
    orchestrate_pydantic_ai_query,
    reset_pydantic_ai_session,
)
from context.vema_mocks import mock_handlers, reset_mocks  # noqa: E402

OUT = ROOT / "artifacts" / "pydantic_ai_085"
CFG = {
    "pydantic_ai": {
        "num_ctx": 4096,
        "compact_high": 0.4,
        "compact_low": 0.22,
        "keep_recent_turns": 4,
        "timeout_seconds": 120,
    }
}


def _log(result) -> list:
    raw = result.raw if isinstance(result.raw, dict) else {}
    return list(raw.get("tool_log") or [])


def _work_prompt(log: list) -> str:
    for name, args, _out in log:
        if name == "maestro_work":
            return str(args.get("prompt") or "")
    return ""


def _status_id(log: list) -> str:
    for name, args, _out in log:
        if name == "maestro_request_status":
            return str(args.get("request_id") or "")
    return ""


def _work_id(log: list) -> str:
    for name, _args, out in log:
        if name != "maestro_work":
            continue
        try:
            obj = json.loads(out)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj.get("ok") and obj.get("request_id"):
            return str(obj["request_id"])
    return ""


def turn(text: str, handlers) -> object:
    return orchestrate_pydantic_ai_query(
        None,
        text,
        prompt_config=CFG,
        mock_handlers=handlers,
    )


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    handlers = mock_handlers()
    rows: list[dict] = []

    # Diagnose Helio-3: inspect delegated prompt, not only the spoken answer.
    helio = turn("Investigate Helio-3.", handlers)
    hlog = _log(helio)
    hprompt = _work_prompt(hlog)
    hlow = (hprompt + " " + (helio.text or "")).casefold()
    fusion = any(
        w in hlow
        for w in ("fusion", "isotope", "nuclear physics", "helium-3", "helium 3")
    )
    rows.append(
        {
            "id": "helio_prompt",
            "ok": bool(_work_id(hlog)) and "helio-3" in hprompt.casefold() and not fusion,
            "work_prompt": hprompt[:400],
            "answer": (helio.text or "")[:240],
            "fusion_language": fusion,
            "tools": [t[0] for t in hlog],
        }
    )

    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    handlers = mock_handlers()

    turn("Note only, no tools: my sky color code is azure-9.", handlers)
    a = turn("Investigate RTF.de.", handlers)
    b = turn("Investigate Trucklog.", handlers)
    rid_a = _work_id(_log(a))
    rid_b = _work_id(_log(b))
    rows.append(
        {
            "id": "two_projects",
            "ok": bool(rid_a) and bool(rid_b) and rid_a != rid_b,
            "rid_a": rid_a,
            "rid_b": rid_b,
            "prompt_a": _work_prompt(_log(a))[:200],
            "prompt_b": _work_prompt(_log(b))[:200],
        }
    )

    compacted = False
    pad_n = 0
    for i in range(12):
        pad_n = i + 1
        turn(
            f"Note only, no tools: my sky color code is azure-{i} and the number is 17.",
            handlers,
        )
        if get_session().last_compact_fingerprint:
            compacted = True
            break
    rows.append(
        {
            "id": "compaction_triggered",
            "ok": compacted,
            "pad_turns": pad_n,
            "fingerprint": get_session().last_compact_fingerprint,
        }
    )

    s1 = turn("Has the RTF.de investigation finished?", handlers)
    s2 = turn("Has the Trucklog investigation finished?", handlers)
    sid1 = _status_id(_log(s1))
    sid2 = _status_id(_log(s2))
    rows.append(
        {
            "id": "status_rtf",
            "ok": sid1 == rid_a and rid_a != "",
            "expected": rid_a,
            "got": sid1,
            "answer": (s1.text or "")[:200],
        }
    )
    rows.append(
        {
            "id": "status_trucklog",
            "ok": sid2 == rid_b and rid_b != "",
            "expected": rid_b,
            "got": sid2,
            "answer": (s2.text or "")[:200],
        }
    )

    ctx = turn("What sky color code did I mention?", handlers)
    clow = (ctx.text or "").casefold()
    rows.append(
        {
            "id": "chat_survived",
            "ok": "azure" in clow and "maestro_work" not in [t[0] for t in _log(ctx)],
            "answer": (ctx.text or "")[:200],
            "tools": [t[0] for t in _log(ctx)],
        }
    )

    reset_pydantic_ai_session(reason="eval")
    fresh = turn("Has the RTF.de investigation finished?", handlers)
    flog = _log(fresh)
    fstatus = _status_id(flog)
    rows.append(
        {
            "id": "new_conversation",
            "ok": fstatus not in {rid_a, rid_b} or not fstatus,
            "status_id": fstatus,
            "tools": [t[0] for t in flog],
            "answer": (fresh.text or "")[:200],
            "ledger": ledger_for(get_session().conversation_id).request_ids,
        }
    )

    report = {
        "passed": sum(1 for r in rows if r.get("ok")),
        "total": len(rows),
        "rows": rows,
    }
    (OUT / "compaction_e2e.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
