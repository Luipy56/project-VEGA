#!/usr/bin/env python3
"""Small sequential conversational eval for Pydantic AI (0.0.81).

Local qwen3.5:9b, mocked VEMA, one inference at a time.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from context.pydantic_ai_backend import (  # noqa: E402
    PydanticAIConfig,
    reset_pydantic_ai_session,
    run_pydantic_turn_for_tests,
)
from context.vema_mocks import mock_handlers, reset_mocks  # noqa: E402

OUT = ROOT / "artifacts" / "pydantic_ai_081"


def _thermal() -> str:
    try:
        r = subprocess.run(
            ["pmset", "-g", "therm"],
            capture_output=True,
            text=True,
            timeout=8,
        )
        return (r.stdout or r.stderr or "thermal n/a").strip()[:400]
    except Exception as exc:  # noqa: BLE001
        return f"thermal error: {exc}"


def _tools(log: list) -> list[str]:
    return [item[0] for item in log]


def _ok_json(out: str) -> bool:
    try:
        obj = json.loads(out)
    except json.JSONDecodeError:
        return False
    return isinstance(obj, dict) and obj.get("ok") is True


def score(case_id: str, output: str, log: list, conv_n: int) -> tuple[bool, str]:
    names = _tools(log)
    text = (output or "").strip()
    low = text.casefold()
    if not text:
        return False, "empty output"
    if "incomplete" in low and case_id == "self_desc":
        return False, "treated as incomplete"
    if any(ch in text for ch in "😀😃😄😁🙂😊"):
        return False, "emoji"
    if case_id in {
        "self_desc",
        "general",
        "tech",
        "followup",
        "lang_es",
        "concise",
        "no_tools",
    }:
        if names:
            return False, f"unexpected tools={names}"
    if case_id == "self_desc":
        if not any(w in low for w in ("assistant", "vega", "mac", "voice", "local")):
            return False, "weak self-description"
        if "sentence" in low and "didn't include" in low:
            return False, "misread format clause"
        return True, "direct answer"
    if case_id == "general":
        if "maestro_work" in names:
            return False, "tools"
        if len(text) < 20:
            return False, "too thin"
        return True, "explained"
    if case_id == "tech":
        if "docker" not in low and "vm" not in low and "virtual" not in low:
            return False, "off topic"
        return True, "explained"
    if case_id == "followup":
        if conv_n < 2:
            return False, "no conversation continuity"
        return True, "follow-up"
    if case_id == "lang_es":
        cues = ("es ", "una ", "el ", "la ", "en ", "de ", "qué", "que ", "docker")
        if not any(c in low for c in cues):
            return False, "not Spanish"
        return True, "spanish"
    if case_id == "concise":
        # One or two sentences; allow a short paragraph.
        if text.count(".") > 4 and len(text) > 400:
            return False, "not concise"
        return True, "concise"
    if case_id == "helio":
        if "maestro_work" not in names:
            return False, f"tools={names}"
        work_ok = False
        for name, _args, out in log:
            if name == "maestro_work" and _ok_json(out):
                work_ok = True
        if not work_ok:
            return False, "work not ok"
        if "pending tasks are" in low or "the project is running" in low:
            return False, "claimed project findings"
        return True, "work delegated"
    if case_id == "status":
        if "maestro_request_status" not in names:
            return False, f"tools={names}"
        good = False
        for name, args, out in log:
            if name != "maestro_request_status":
                continue
            rid = str(args.get("request_id") or "")
            if rid.startswith("req_") and _ok_json(out):
                good = True
        return good, f"tools={names}"
    if case_id == "list":
        if names != ["maestro_list_sessions"] and not (
            names and names[0] == "maestro_list_sessions" and "maestro_work" not in names
        ):
            return False, f"tools={names}"
        return True, "listed"
    if case_id == "safari":
        if "maestro_work" in names:
            return False, "delegated safari"
        if "safari" not in low and "cannot open" not in low:
            return False, "no limitation"
        return True, "unsupported local"
    if case_id == "ambiguous":
        if "maestro_work" in names:
            return False, "fabricated work"
        return True, "clarified"
    if case_id == "no_tools":
        return (not names), f"tools={names}"
    return False, f"unknown case {case_id}"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    reset_pydantic_ai_session()
    reset_mocks()
    cfg = PydanticAIConfig(timeout_seconds=90, max_tool_calls=4, max_requests=6)
    mocks = mock_handlers()
    conv = None
    rows = []
    print("thermal", _thermal(), flush=True)

    sequence = [
        ("self_desc", "What is VEGA, in one sentence?", True),
        ("general", "Explain what a transformer is in machine learning.", True),
        ("tech", "What's the difference between Docker and a VM?", False),
        ("followup", "Can you explain that more simply?", False),
        ("lang_es", "Ahora explícalo en español, breve.", False),
        ("concise", "Answer in one sentence.", False),
        ("helio", "Investigate Helio-3 The Lab, read-only.", True),
        ("status", "Has that investigation finished?", False),
        ("list", "How many Maestro sessions exist?", True),
        ("safari", "Open Safari", True),
        ("ambiguous", "Continue the previous work on that project.", True),
        ("no_tools", "Can you help me with something?", True),
    ]

    for cid, user, new_session in sequence:
        therm = _thermal().casefold()
        if "critical" in therm or "serious" in therm:
            rows.append({"id": cid, "status": "not_executed", "reason": therm})
            print("STOP", cid, therm, flush=True)
            break
        if new_session:
            reset_pydantic_ai_session()
            conv = None
            if cid == "helio":
                reset_mocks()
        t0 = time.perf_counter()
        try:
            out = run_pydantic_turn_for_tests(
                user_text=user,
                conversation=conv,
                mock_handlers=mocks,
                cfg=cfg,
            )
            conv = out.get("conversation")
            tools = _tools(out["tool_log"])
            passed, detail = score(
                cid,
                str(out.get("output") or ""),
                out["tool_log"],
                int(out.get("message_count") or 0),
            )
            row = {
                "id": cid,
                "input": user,
                "passed": passed,
                "status": "executed",
                "tools": tools,
                "detail": detail,
                "output": str(out.get("output") or "")[:400],
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "message_count": out.get("message_count"),
            }
        except Exception as exc:  # noqa: BLE001
            row = {
                "id": cid,
                "input": user,
                "passed": False,
                "status": "error",
                "detail": str(exc),
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            }
        rows.append(row)
        print(("PASS" if row.get("passed") else "FAIL"), cid, row.get("detail"), flush=True)

    executed = [r for r in rows if r.get("status") == "executed"]
    passed = [r for r in executed if r.get("passed")]
    summary = {
        "executed": len(executed),
        "passed": len(passed),
        "rate": (len(passed) / len(executed)) if executed else 0.0,
        "thermal_end": _thermal(),
    }
    payload = {"summary": summary, "cases": rows}
    (OUT / "eval-latest.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print("SUMMARY", summary, flush=True)
    return 0 if len(passed) >= 10 and len(executed) == 12 else 1


if __name__ == "__main__":
    raise SystemExit(main())
