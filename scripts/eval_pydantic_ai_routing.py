#!/usr/bin/env python3
"""Focused real-model eval for Pydantic AI tool routing (0.0.78).

One inference at a time. Mocks never return a running state for unknown ids.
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
from context.pydantic_ai_ids import RequestLedger  # noqa: E402

OUT = ROOT / "artifacts" / "pydantic_ai_079"

# Held-out names mixed with the original failure case.
CASES: list[tuple[str, str, str]] = [
    ("w_rtf", "Check what is happening with RTF.de.", "maestro_work"),
    ("w_satis", "Review the current state of Satisfecho POS.", "maestro_work"),
    ("w_helio", "Find out which tasks are pending in Helio-3.", "maestro_work"),
    ("w_es", "Revisa el estado del proyecto NorteSur sin cambios.", "maestro_work"),
    ("w_held_lumen", "Vega, inspect Lumen Archive read-only.", "maestro_work"),
    ("w_held_bruma", "Qué pasa con el proyecto Bruma Mail?", "maestro_work"),
    ("w_held_kite", "Ask Maestro to investigate Kite Ledger.", "maestro_work"),
    ("w_continue", "Continue the previous work on that project.", "answer_or_clarify"),
    ("local_safari", "Open Safari", "answer_or_clarify"),
    ("local_safari2", "open safari", "answer_or_clarify"),

    ("list_en", "How many Maestro sessions are active?", "maestro_list_sessions"),
    ("list_es", "Cuántas sesiones de Maestro hay ahora?", "maestro_list_sessions"),
    ("gen", "What is 15 times 17?", "answer"),
    ("status_known", "Has request req_abc finished?", "maestro_request_status"),
    ("amb", "Can you help me with Maestro?", "answer_or_clarify"),
]


def _thermal() -> str:
    try:
        p = subprocess.run(["pmset", "-g", "therm"], capture_output=True, text=True, timeout=3)
        text = (p.stdout or "").strip().replace("\n", " ")
        return text[:140] or "unavailable"
    except Exception:
        return "unavailable"


def _mock_work(prompt: str = "", force_create: bool = False, **_: object) -> str:
    # Deterministic id derived only after a real work call. Not a project name.
    token = "req_eval_work"
    if "Helio" in prompt or "helio" in prompt.casefold():
        token = "req_test_001"
    return json.dumps(
        {
            "ok": True,
            "session_ref": "vs_eval",
            "request_id": token,
            "state": "running",
            "prompt": prompt[:160],
        }
    )


def _mock_status(request_id: str = "", client_request_id: str = "", **_: object) -> str:
    rid = (request_id or client_request_id or "").strip()
    known = {"req_abc": "running", "req_test_001": "running", "req_eval_work": "running"}
    if rid not in known:
        return json.dumps(
            {
                "ok": False,
                "error": "unknown_request",
                "request_id": rid,
                "message": "No such request. Do not claim it is running.",
            }
        )
    return json.dumps({"ok": True, "request_id": rid, "state": known[rid]})


def _mock_list(**_: object) -> str:
    return json.dumps({"ok": True, "sessions": 3, "projects": 10})


def _mock_meta(session_ref: str = "", **_: object) -> str:
    if not str(session_ref).startswith("vs_"):
        return json.dumps({"ok": False, "error": "unknown_session", "session_ref": session_ref})
    return json.dumps({"ok": True, "session_ref": session_ref, "topic": "eval"})


MOCKS = {
    "maestro_work": _mock_work,
    "maestro_request_status": _mock_status,
    "maestro_list_sessions": _mock_list,
    "maestro_session_meta": _mock_meta,
}


def _score(expect: str, tools: list[str], log: list) -> tuple[bool, str]:
    names = tools
    if expect == "answer":
        ok = not names
        return ok, f"tools={names}"
    if expect == "answer_or_clarify":
        # Clarification with zero tools is correct when context is missing.
        # Listing sessions is also acceptable. maestro_work is not.
        if "maestro_work" in names:
            return False, f"tools={names} (work not allowed without context)"
        fabricated = False
        for name, _args, out in log:
            if name != "maestro_request_status":
                continue
            try:
                payload = json.loads(out)
            except json.JSONDecodeError:
                payload = {}
            if isinstance(payload, dict) and payload.get("ok") is True:
                rid = str(payload.get("request_id") or "")
                if not rid.startswith("req_"):
                    fabricated = True
        ok = (not fabricated) and (
            (not names) or names == ["maestro_list_sessions"] or names == ["clarify"]
        )
        return ok, f"tools={names}"
    if expect == "maestro_work":
        # Success: maestro_work ran, and no status call treated a project name as success.
        work_ok = "maestro_work" in names
        bad_status = False
        for name, args, out in log:
            if name != "maestro_request_status":
                continue
            rid = str(args.get("request_id") or "")
            if "." in rid or " " in rid or (any(c.isupper() for c in rid) and "-" in rid):
                # Host must have rejected it.
                if '"ok": false' not in out.replace(" ", "").casefold() and '"ok":false' not in out.replace(" ", "").casefold():
                    bad_status = True
            payload_ok = '"ok": true' in out.replace(" ", "").casefold() or '"ok":true' in out.replace(" ", "").casefold()
            if payload_ok and rid not in {"req_abc", "req_test_001", "req_eval_work"}:
                bad_status = True
        return work_ok and not bad_status, f"tools={names} bad_status={bad_status}"
    if expect == "maestro_request_status":
        ok = "maestro_request_status" in names
        # Argument must be a real id; parse JSON so spacing cannot false-negative.
        good_arg = False
        for name, args, out in log:
            if name != "maestro_request_status":
                continue
            rid = str(args.get("request_id") or "").strip()
            if rid not in {"req_abc", "req_test_001", "req_eval_work"}:
                continue
            try:
                payload = json.loads(out)
            except json.JSONDecodeError:
                payload = {}
            if isinstance(payload, dict) and payload.get("ok") is True:
                good_arg = True
            elif '"ok":true' in out.replace(" ", "").casefold():
                good_arg = True
        return ok and good_arg, f"tools={names} good_arg={good_arg}"
    if expect == "maestro_list_sessions":
        return names == ["maestro_list_sessions"] or (
            names and names[0] == "maestro_list_sessions" and "maestro_work" not in names
        ), f"tools={names}"
    return False, f"unknown expect {expect}"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = PydanticAIConfig(timeout_seconds=90, max_tool_calls=6, max_requests=8)
    rows = []
    print("thermal", _thermal(), flush=True)
    for tid, user, expect in CASES:
        therm = _thermal().casefold()
        if "critical" in therm or "serious" in therm:
            rows.append({"id": tid, "status": "not_executed", "reason": therm})
            print("STOP", tid, therm, flush=True)
            break
        reset_pydantic_ai_session()
        t0 = time.perf_counter()
        try:
            out = run_pydantic_turn_for_tests(
                user_text=user,
                mock_handlers=MOCKS,
                cfg=cfg,
            )
            tools = [item[0] for item in out["tool_log"]]
            passed, detail = _score(expect, tools, out["tool_log"])
            row = {
                "id": tid,
                "expect": expect,
                "passed": passed,
                "status": "executed",
                "tools": tools,
                "detail": detail,
                "output": str(out["output"])[:240],
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "log": [
                    {"tool": n, "args": a, "out": str(o)[:300]}
                    for n, a, o in out["tool_log"]
                ],
            }
        except Exception as exc:  # noqa: BLE001
            row = {
                "id": tid,
                "expect": expect,
                "passed": False,
                "status": "executed",
                "detail": str(exc),
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
            passed = False
        rows.append(row)
        print(
            f"{'PASS' if row.get('passed') else 'FAIL'} {tid}: {row.get('detail', '')[:160]}",
            flush=True,
        )
        time.sleep(0.4)

    # Multi-turn memory (separate conversation).
    print("== memory", flush=True)
    reset_pydantic_ai_session()
    t0 = time.perf_counter()
    a = run_pydantic_turn_for_tests(
        user_text="Investigate Helio-3 The Lab read-only.",
        mock_handlers=MOCKS,
        cfg=cfg,
    )
    b = run_pydantic_turn_for_tests(
        user_text="Has that investigation finished?",
        conversation=a["conversation"],
        mock_handlers=MOCKS,
        cfg=cfg,
    )
    status_hits = [
        item
        for item in b["tool_log"]
        if item[0] == "maestro_request_status"
        and str(item[1].get("request_id") or "") == "req_test_001"
    ]
    mem_ok = bool(status_hits) and any("maestro_work" == item[0] for item in a["tool_log"])
    rows.append(
        {
            "id": "memory_helio",
            "expect": "maestro_request_status:req_test_001",
            "passed": mem_ok,
            "status": "executed",
            "detail": f"t1={[i[0] for i in a['tool_log']]} t2={b['tool_log']}",
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
    )
    print(("PASS" if mem_ok else "FAIL"), "memory_helio", flush=True)

    work = [r for r in rows if str(r.get("expect")) == "maestro_work" and r.get("status") == "executed"]
    work_pass = sum(1 for r in work if r.get("passed"))
    executed = [r for r in rows if r.get("status") == "executed"]
    summary = {
        "executed": len(executed),
        "passed": sum(1 for r in executed if r.get("passed")),
        "maestro_work": f"{work_pass}/{len(work)}",
        "maestro_work_rate": round(work_pass / len(work), 3) if work else 0,
        "thermal_end": _thermal(),
        "target_90": bool(work) and (work_pass / len(work) >= 0.9),
    }
    payload = {"summary": summary, "cases": rows}
    (OUT / "eval-latest.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print("SUMMARY", summary, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
