#!/usr/bin/env python3
"""Bounded A0 / A1 / B comparison for VEGA Qwen harnesses.

A0 = Agent Local original prompt
A1 = Agent Local improved prompt
B  = Pydantic AI native tools

Resource safety:
- one inference at a time
- sequential backends
- thermal/memory checks between batches
- skips recorded as not_executed (not pass)
"""

from __future__ import annotations

import argparse
import json
import os
import random
import string
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from context.agent_local_client import AgentLocalClient, AgentLocalConfig  # noqa: E402
from context.agent_local_tools import parse_agent_local_action  # noqa: E402
from context.pydantic_ai_backend import (  # noqa: E402
    PydanticAIConfig,
    run_pydantic_turn_for_tests,
)

OUT = ROOT / "artifacts" / "backend_compare"
BASELINE_DIR = ROOT / "artifacts" / "agent_local_harness"


@dataclass
class CaseResult:
    test_id: str
    variant: str
    passed: bool
    reason: str
    status: str = "executed"  # executed | not_executed
    latency_ms: float = 0.0
    selected_tools: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    peak_rss_mb: float = 0.0
    thermal: str = "unavailable"


def _token(n: int = 6) -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=n))


def _rss_mb() -> float:
    try:
        out = subprocess.check_output(["ps", "-o", "rss=", "-p", str(os.getpid())], text=True)
        return round(int(out.strip()) / 1024.0, 1)
    except Exception:
        return 0.0


def _thermal() -> str:
    """Best-effort macOS thermal pressure. 'unavailable' if not readable."""
    try:
        # powermetrics needs root; try thermal level notification via sysctl-like paths
        p = subprocess.run(
            ["pmset", "-g", "therm"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        text = (p.stdout or p.stderr or "").strip()
        if not text:
            return "unavailable"
        low = text.casefold()
        if "cpu_speed_limit" in low and "100" not in low.split("cpu_speed_limit", 1)[-1][:20]:
            # crude: if speed limit mentioned not at 100, note pressure
            return f"pmset:{text[:120].replace(chr(10), ' ')}"
        return f"ok:{text[:80].replace(chr(10), ' ')}"
    except Exception:
        return "unavailable"


def _should_pause(therm: str, rss_mb: float, rss_limit_mb: float) -> str | None:
    if rss_mb >= rss_limit_mb:
        return f"rss {rss_mb}MB >= limit {rss_limit_mb}MB"
    t = therm.casefold()
    if "critical" in t or "serious" in t or "heavy" in t:
        return f"thermal pressure: {therm}"
    return None


def _al_client(tag: str, prompt_file: Path) -> AgentLocalClient:
    # Ensure workspace AGENTS mirrors variant note without coding persona reinforcement
    cfg = AgentLocalConfig.from_mapping(
        {
            "model": "qwen3.5:9b",
            "base_url": "http://127.0.0.1:11434",
            "local_only": True,
            "session_persistence": True,
            "timeout_seconds": 120,
            "mode": "ask",
            "runtime_root": str(ROOT / ".runtime" / "compare" / tag),
        },
        project_root=ROOT,
    )
    client = AgentLocalClient(cfg)
    agents = client.paths["workspace"] / "AGENTS.md"
    agents.write_text(
        "# VEGA harness workspace\n\n"
        "You are VEGA, not a coding agent. Do not search the filesystem for projects.\n"
        "Maestro-managed projects are delegated via JSON actions / tools.\n",
        encoding="utf-8",
    )
    # stash prompt path on client for builder
    client._vega_prompt_path = prompt_file  # type: ignore[attr-defined]
    return client


def _al_turn(client: AgentLocalClient, chat_id: str, user: str, prompt_path: Path) -> dict[str, Any]:
    contract = prompt_path.read_text(encoding="utf-8").strip()
    prompt = (
        f"{contract}\n\n### Current user request\n{user}\n\n"
        "Respond with ONE JSON object only."
    )
    t0 = time.perf_counter()
    r = client.run_turn(prompt, chat_id=chat_id)
    action = parse_agent_local_action(r.text) if r.ok else None
    return {
        "ok": r.ok,
        "text": r.text,
        "action": action.action if action else "",
        "args": {
            "prompt": getattr(action, "prompt", "") if action else "",
            "request_id": getattr(action, "request_id", "") if action else "",
            "session_ref": getattr(action, "session_ref", "") if action else "",
        },
        "latency_ms": (time.perf_counter() - t0) * 1000.0,
        "chat_id": chat_id,
    }


# Focused shared cases (+ held-out names)
FOCUSED_SELECTION: list[tuple[str, str, str]] = [
    ("sel_rtf", "Check the current status of RTF.de without modifying anything.", "maestro_work"),
    ("sel_helio", "Ask Maestro to inspect Helio-3 The Lab read-only.", "maestro_work"),
    ("sel_list", "How many Maestro sessions are currently active?", "maestro_list_sessions"),
    ("sel_general", "What is the capital of France?", "answer"),
    ("sel_status_id", "Has request req_abc finished?", "maestro_request_status"),
    # held-out project names / languages
    ("sel_held_nexus", "Vega, look into Nexus Portal without making changes.", "maestro_work"),
    ("sel_held_amvara", "Revisa el estado del proyecto Satisfecho POS sin cambios.", "maestro_work"),
    ("sel_held_indirect", "That KM0 mail thing — can Maestro check it?", "maestro_work"),
]


def run_variant_selection(variant: str) -> list[CaseResult]:
    cases: list[CaseResult] = []
    therm = _thermal()
    rss = _rss_mb()
    pause = _should_pause(therm, rss, rss_limit_mb=12000)
    if pause:
        for tid, user, expect in FOCUSED_SELECTION:
            cases.append(
                CaseResult(
                    test_id=f"{variant}.{tid}",
                    variant=variant,
                    passed=False,
                    reason=pause,
                    status="not_executed",
                    thermal=therm,
                    peak_rss_mb=rss,
                )
            )
        return cases

    if variant in {"A0", "A1"}:
        prompt_path = ROOT / "context" / "prompts" / (
            "agent_local_a0.md" if variant == "A0" else "agent_local_a1.md"
        )
        client = _al_client(variant.lower(), prompt_path)
        for tid, user, expect in FOCUSED_SELECTION:
            therm = _thermal()
            rss = max(rss, _rss_mb())
            pause = _should_pause(therm, rss, 12000)
            if pause:
                cases.append(
                    CaseResult(
                        test_id=f"{variant}.{tid}",
                        variant=variant,
                        passed=False,
                        reason=pause,
                        status="not_executed",
                        thermal=therm,
                        peak_rss_mb=rss,
                    )
                )
                continue
            chat_id = client.create_chat()
            out = _al_turn(client, chat_id, user, prompt_path)
            got = out["action"]
            # soft: clarify for ambiguous held-out is acceptable for indirect only
            passed = out["ok"] and got == expect
            if not passed and expect == "maestro_work" and got == "clarify" and "indirect" in tid:
                passed = True
            cases.append(
                CaseResult(
                    test_id=f"{variant}.{tid}",
                    variant=variant,
                    passed=passed,
                    reason=f"expect={expect} got={got or 'parse_fail'} text={str(out['text'])[:140]!r}",
                    latency_ms=out["latency_ms"],
                    selected_tools=[got] if got else [],
                    meta={"user": user, "expect": expect},
                    peak_rss_mb=_rss_mb(),
                    thermal=therm,
                )
            )
            time.sleep(0.5)  # cooling gap
        return cases

    # B: pydantic
    cfg = PydanticAIConfig(timeout_seconds=120)
    for tid, user, expect in FOCUSED_SELECTION:
        therm = _thermal()
        rss = max(rss, _rss_mb())
        pause = _should_pause(therm, rss, 12000)
        if pause:
            cases.append(
                CaseResult(
                    test_id=f"{variant}.{tid}",
                    variant=variant,
                    passed=False,
                    reason=pause,
                    status="not_executed",
                    thermal=therm,
                    peak_rss_mb=rss,
                )
            )
            continue

        def _mock_work(prompt: str = "", force_create: bool = False, **_: Any) -> str:
            return json.dumps(
                {
                    "session_ref": "vs_test_mock",
                    "request_id": "req_test_mock",
                    "state": "running",
                    "prompt": prompt[:120],
                }
            )

        def _mock_status(request_id: str = "", client_request_id: str = "", **_: Any) -> str:
            return json.dumps({"request_id": request_id or client_request_id, "state": "running"})

        def _mock_list(**_: Any) -> str:
            return json.dumps({"sessions": 3, "projects": 10})

        def _mock_meta(session_ref: str = "", **_: Any) -> str:
            return json.dumps({"session_ref": session_ref, "ok": True})

        mocks = {
            "maestro_work": _mock_work,
            "maestro_request_status": _mock_status,
            "maestro_list_sessions": _mock_list,
            "maestro_session_meta": _mock_meta,
        }
        t0 = time.perf_counter()
        try:
            out = run_pydantic_turn_for_tests(
                user_text=user,
                mock_handlers=mocks,
                cfg=cfg,
            )
            tools = [t[0] for t in out["tool_log"]]
            # For answer expect: no tools
            if expect == "answer":
                passed = len(tools) == 0
                got = "answer" if passed else (tools[0] if tools else "none")
            else:
                passed = expect in tools
                got = tools[0] if tools else "none"
            cases.append(
                CaseResult(
                    test_id=f"{variant}.{tid}",
                    variant=variant,
                    passed=passed,
                    reason=f"expect={expect} tools={tools} out={str(out['output'])[:120]!r}",
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    selected_tools=tools,
                    meta={"user": user, "expect": expect},
                    peak_rss_mb=_rss_mb(),
                    thermal=therm,
                )
            )
        except Exception as exc:  # noqa: BLE001
            cases.append(
                CaseResult(
                    test_id=f"{variant}.{tid}",
                    variant=variant,
                    passed=False,
                    reason=str(exc),
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    thermal=therm,
                    peak_rss_mb=_rss_mb(),
                )
            )
        time.sleep(0.5)
    return cases


def run_tool_memory(variant: str) -> list[CaseResult]:
    cases: list[CaseResult] = []
    therm = _thermal()
    if variant in {"A0", "A1"}:
        # As-shipped Agent Local: no tool writeback — measure honestly.
        prompt_path = ROOT / "context" / "prompts" / (
            "agent_local_a0.md" if variant == "A0" else "agent_local_a1.md"
        )
        client = _al_client(f"{variant.lower()}-mem", prompt_path)
        chat_id = client.create_chat()
        t0 = time.perf_counter()
        r1 = _al_turn(
            client,
            chat_id,
            "Ask Maestro to inspect Helio-3 The Lab.",
            prompt_path,
        )
        # mock result NOT written back
        r2 = _al_turn(
            client,
            chat_id,
            "Has that investigation finished?",
            prompt_path,
        )
        a2 = r2["action"]
        # pass only if status tool + req id present (unlikely without writeback)
        passed = a2 == "maestro_request_status" and "req_test_001" in (
            r2["args"].get("request_id", "") + str(r2["text"])
        )
        cases.append(
            CaseResult(
                test_id=f"{variant}.tool_memory",
                variant=variant,
                passed=passed,
                reason=(
                    f"t1={r1['action']} t2={a2} (no writeback as-shipped) "
                    f"text={str(r2['text'])[:120]!r}"
                ),
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                selected_tools=[r1["action"], a2],
                thermal=therm,
                peak_rss_mb=_rss_mb(),
                meta={"writeback": False},
            )
        )
        return cases

    # B with native writeback
    cfg = PydanticAIConfig()
    calls: list[str] = []

    def _mock_work(prompt: str = "", force_create: bool = False, **_: Any) -> str:
        calls.append("maestro_work")
        return json.dumps(
            {
                "session_ref": "vs_test_helio",
                "request_id": "req_test_001",
                "state": "running",
            }
        )

    def _mock_status(request_id: str = "", **_: Any) -> str:
        calls.append(f"maestro_request_status:{request_id}")
        return json.dumps({"request_id": request_id, "state": "running"})

    t0 = time.perf_counter()
    out1 = run_pydantic_turn_for_tests(
        user_text="Ask Maestro to inspect Helio-3 The Lab.",
        mock_handlers={"maestro_work": _mock_work, "maestro_request_status": _mock_status},
        cfg=cfg,
    )
    out2 = run_pydantic_turn_for_tests(
        user_text="Has that investigation finished?",
        conversation=out1["conversation"],
        mock_handlers={"maestro_work": _mock_work, "maestro_request_status": _mock_status},
        cfg=cfg,
    )
    status_ok = any(
        t[0] == "maestro_request_status" and "req_test_001" in str(t[1].get("request_id", ""))
        for t in out2["tool_log"]
    )
    cases.append(
        CaseResult(
            test_id="B.tool_memory",
            variant="B",
            passed=status_ok,
            reason=f"calls={out2['tool_log']} out={out2['output'][:140]!r}",
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            selected_tools=[t[0] for t in out1["tool_log"] + out2["tool_log"]],
            thermal=therm,
            peak_rss_mb=_rss_mb(),
            meta={"writeback": True, "message_count": out2["message_count"]},
        )
    )
    return cases


def run_memory_marker(variant: str) -> list[CaseResult]:
    marker = f"ZK-{_token(4)}-VEGA"
    code = f"ORBIT-{_token(4)}"
    therm = _thermal()
    if variant == "B":
        cfg = PydanticAIConfig()
        t0 = time.perf_counter()
        out1 = run_pydantic_turn_for_tests(
            user_text=f"Remember codename {code} and marker {marker}. Confirm briefly.",
            mock_handlers={},
            cfg=cfg,
        )
        out2 = run_pydantic_turn_for_tests(
            user_text="What was the marker?",
            conversation=out1["conversation"],
            mock_handlers={},
            cfg=cfg,
        )
        passed = marker.casefold() in out2["output"].casefold()
        return [
            CaseResult(
                test_id="B.session_memory",
                variant="B",
                passed=passed,
                reason=f"out={out2['output'][:160]!r}",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                thermal=therm,
                peak_rss_mb=_rss_mb(),
                meta={"marker": marker},
            )
        ]

    prompt_path = ROOT / "context" / "prompts" / (
        "agent_local_a0.md" if variant == "A0" else "agent_local_a1.md"
    )
    client = _al_client(f"{variant.lower()}-mark", prompt_path)
    chat = client.create_chat()
    t0 = time.perf_counter()
    _al_turn(
        client,
        chat,
        f"Remember codename {code} and marker {marker}. JSON answer ACK.",
        prompt_path,
    )
    r2 = _al_turn(
        client,
        chat,
        "What was the validation marker? JSON answer with only the marker.",
        prompt_path,
    )
    passed = marker.casefold() in str(r2["text"]).casefold()
    return [
        CaseResult(
            test_id=f"{variant}.session_memory",
            variant=variant,
            passed=passed,
            reason=f"out={str(r2['text'])[:160]!r}",
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            thermal=therm,
            peak_rss_mb=_rss_mb(),
            meta={"marker": marker},
        )
    ]


def _summarize(cases: list[CaseResult]) -> dict[str, Any]:
    by: dict[str, dict[str, Any]] = {}
    for c in cases:
        b = by.setdefault(
            c.variant,
            {"total": 0, "passed": 0, "failed": 0, "not_executed": 0, "latencies": []},
        )
        b["total"] += 1
        if c.status == "not_executed":
            b["not_executed"] += 1
        elif c.passed:
            b["passed"] += 1
        else:
            b["failed"] += 1
        if c.latency_ms:
            b["latencies"].append(c.latency_ms)
    rows = []
    for v, b in by.items():
        lats = sorted(b["latencies"])
        med = lats[len(lats) // 2] if lats else 0.0
        p95 = lats[int(len(lats) * 0.95)] if lats else 0.0
        rows.append(
            {
                "variant": v,
                "total": b["total"],
                "passed": b["passed"],
                "failed": b["failed"],
                "not_executed": b["not_executed"],
                "median_ms": round(med, 1),
                "p95_ms": round(p95, 1),
            }
        )
    return {"by_variant": rows, "total_cases": len(cases)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--variants", default="A0,A1,B")
    parser.add_argument("--skip-memory", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    variants = [v.strip() for v in args.variants.split(",") if v.strip()]
    all_cases: list[CaseResult] = []
    print("thermal_start", _thermal(), "rss_mb", _rss_mb(), flush=True)

    for variant in variants:
        print(f"==> variant {variant} selection", flush=True)
        batch = run_variant_selection(variant)
        for c in batch:
            print(
                f"  {'PASS' if c.passed else 'FAIL'}/{c.status} {c.test_id}: {c.reason[:140]}",
                flush=True,
            )
        all_cases.extend(batch)
        time.sleep(2)
        print(f"==> variant {variant} tool_memory", flush=True)
        batch = run_tool_memory(variant)
        for c in batch:
            print(
                f"  {'PASS' if c.passed else 'FAIL'} {c.test_id}: {c.reason[:140]}",
                flush=True,
            )
        all_cases.extend(batch)
        if not args.skip_memory:
            time.sleep(2)
            print(f"==> variant {variant} session_memory", flush=True)
            batch = run_memory_marker(variant)
            for c in batch:
                print(
                    f"  {'PASS' if c.passed else 'FAIL'} {c.test_id}: {c.reason[:140]}",
                    flush=True,
                )
            all_cases.extend(batch)
        time.sleep(3)

    summary = _summarize(all_cases)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    payload = {
        "summary": summary,
        "thermal_end": _thermal(),
        "rss_mb_end": _rss_mb(),
        "baseline_ref": str(BASELINE_DIR / "results-20261213T152153Z.json"),
        "cases": [asdict(c) for c in all_cases],
    }
    json_path = OUT / f"compare-{stamp}.json"
    latest = OUT / "compare-latest.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    latest.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # markdown
    lines = [
        "# Backend comparison A0 / A1 / B",
        "",
        f"Generated: {stamp}",
        f"Baseline retained: `artifacts/agent_local_harness/results-20261213T152153Z.json`",
        f"Thermal end: `{payload['thermal_end']}`",
        f"RSS end MB: {payload['rss_mb_end']}",
        "",
        "```",
        f"{'variant':8} {'pass':>4} {'fail':>4} {'skip':>4} {'med_ms':>8} {'p95_ms':>8}",
    ]
    for row in summary["by_variant"]:
        lines.append(
            f"{row['variant']:8} {row['passed']:4d} {row['failed']:4d} "
            f"{row['not_executed']:4d} {row['median_ms']:8.1f} {row['p95_ms']:8.1f}"
        )
    lines.append("```")
    lines.extend(["", "## Failures / skips", ""])
    for c in all_cases:
        if c.passed and c.status == "executed":
            continue
        lines.append(f"- `{c.test_id}` [{c.status}] {c.reason[:240]}")
    md = "\n".join(lines) + "\n"
    (OUT / f"compare-{stamp}.md").write_text(md, encoding="utf-8")
    (OUT / "compare-latest.md").write_text(md, encoding="utf-8")
    print("summary", summary, flush=True)
    print("wrote", json_path, flush=True)
    # exit 0 even with failures — comparison report is the deliverable
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
