#!/usr/bin/env python3
"""0.0.86 lifecycle eval: fresh status, facts after compact, new conversation."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["VEGA_VEMA_MOCK"] = "1"
os.environ.pop("VEGA_TEST_MODE", None)

from context.conversation_session import get_session, reset_session_for_tests  # noqa: E402
from context.pydantic_ai_backend import (  # noqa: E402
    orchestrate_pydantic_ai_query,
    reset_pydantic_ai_session,
)
from context.vema_mocks import mock_handlers, reset_mocks  # noqa: E402

OUT = ROOT / "artifacts" / "pydantic_ai_086"
CFG = {
    "pydantic_ai": {
        "num_ctx": 2800,
        "compact_high": 0.42,
        "compact_low": 0.2,
        "keep_recent_turns": 2,
        "timeout_seconds": 120,
    }
}


def turn(text: str, handlers):
    return orchestrate_pydantic_ai_query(
        None, text, prompt_config=CFG, mock_handlers=handlers
    )


def log_of(result) -> list:
    raw = result.raw if isinstance(result.raw, dict) else {}
    return list(raw.get("tool_log") or [])


def work_prompt(log: list) -> str:
    for name, args, _out in log:
        if name == "maestro_work":
            return str(args.get("prompt") or "")
    return ""


def status_id(log: list) -> str:
    for name, args, _out in log:
        if name == "maestro_request_status":
            return str(args.get("request_id") or "")
    return ""


def work_id(log: list) -> str:
    for name, _args, out in log:
        if name != "maestro_work":
            continue
        try:
            obj = json.loads(out)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj.get("request_id"):
            return str(obj["request_id"])
    return ""


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    handlers = mock_handlers()
    rows: list[dict] = []

    detailed = (
        "Investigate Helio-3. Keep the public API. "
        "Do not redesign it. Report blockers only."
    )
    helio = turn("Investigate Helio-3.", handlers)
    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    handlers = mock_handlers()
    deep = turn(detailed, handlers)
    hprompt = work_prompt(log_of(helio))
    dprompt = work_prompt(log_of(deep))
    rows.append(
        {
            "id": "helio_prompt",
            "ok": "helio-3" in hprompt.casefold()
            and "fusion" not in hprompt.casefold()
            and "isotope" not in hprompt.casefold(),
            "work_prompt": hprompt[:300],
        }
    )
    rows.append(
        {
            "id": "helio_constraints",
            "ok": "public api" in dprompt.casefold() and "redesign" in dprompt.casefold(),
            "work_prompt": dprompt[:400],
        }
    )

    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    handlers = mock_handlers()

    turn("Remember this fact: my desk code is azure-9.", handlers)
    turn("Remember this fact: the spare key is in the blue tin.", handlers)
    a = turn("Investigate RTF.de.", handlers)
    b = turn("Investigate Trucklog.", handlers)
    rid_a = work_id(log_of(a))
    rid_b = work_id(log_of(b))
    rows.append(
        {
            "id": "two_projects",
            "ok": rid_a == "req_gui_001" and rid_b == "req_gui_002",
            "rid_a": rid_a,
            "rid_b": rid_b,
            "prompt_a": work_prompt(log_of(a))[:160],
            "prompt_b": work_prompt(log_of(b))[:160],
        }
    )

    pad_n = 0
    for i in range(6):
        pad_n = i + 1
        turn(
            f"Note {i}: continue the conversation. No tools. Marker m{i}.",
            handlers,
        )
        if get_session().last_compact_fingerprint:
            break
    rows.append(
        {
            "id": "compaction_triggered",
            "ok": bool(get_session().last_compact_fingerprint)
            and "azure-9" in (get_session().summary or ""),
            "pad_turns": pad_n,
            "fingerprint": get_session().last_compact_fingerprint,
            "summary_has_azure": "azure-9" in (get_session().summary or ""),
        }
    )

    s1 = turn("Has the RTF.de investigation finished?", handlers)
    s2 = turn("Has the Trucklog investigation finished?", handlers)
    rows.append(
        {
            "id": "status_rtf",
            "ok": status_id(log_of(s1)) == "req_gui_001"
            and "completed" in (s1.text or "").casefold()
            and "still running" not in (s1.text or "").casefold(),
            "got": status_id(log_of(s1)),
            "answer": (s1.text or "")[:200],
        }
    )
    rows.append(
        {
            "id": "status_trucklog",
            "ok": status_id(log_of(s2)) == "req_gui_002"
            and "completed" in (s2.text or "").casefold()
            and "still running" not in (s2.text or "").casefold(),
            "got": status_id(log_of(s2)),
            "answer": (s2.text or "")[:200],
        }
    )

    recall = turn("What desk code did I ask you to remember?", handlers)
    key = turn("Where did I say the spare key is?", handlers)
    rows.append(
        {
            "id": "fact_desk",
            "ok": "azure-9" in (recall.text or "").casefold(),
            "answer": (recall.text or "")[:240],
            "summary": (get_session().summary or "")[:300],
        }
    )
    rows.append(
        {
            "id": "fact_key",
            "ok": "blue tin" in (key.text or "").casefold(),
            "answer": (key.text or "")[:240],
        }
    )

    reset_pydantic_ai_session(reason="eval")
    fresh = turn("Has the RTF.de investigation finished?", handlers)
    flog = log_of(fresh)
    rows.append(
        {
            "id": "new_conversation",
            "ok": "maestro_work" not in [t[0] for t in flog]
            and status_id(flog) == ""
            and "request id" in (fresh.text or "").casefold(),
            "tools": [t[0] for t in flog],
            "answer": (fresh.text or "")[:240],
        }
    )

    report = {
        "passed": sum(1 for row in rows if row.get("ok")),
        "total": len(rows),
        "rows": rows,
    }
    (OUT / "compaction_e2e.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
