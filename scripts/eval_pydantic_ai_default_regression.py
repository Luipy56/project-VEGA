#!/usr/bin/env python3
"""Short post-switch regression: default pydantic_ai, mocked VEMA, local Qwen."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.pop("VEGA_AGENT_BACKEND", None)
os.environ["VEGA_VEMA_MOCK"] = "1"
os.environ["VEGA_TEST_MODE"] = "1"
os.environ.pop("VEGA_ALLOW_LIVE_VEMA", None)

from context.agent_local_client import agent_backend_name  # noqa: E402
from context.pydantic_ai_backend import (  # noqa: E402
    PydanticAIConfig,
    reset_pydantic_ai_session,
    run_pydantic_turn_for_tests,
)
from context.vema_mocks import mock_handlers, reset_mocks  # noqa: E402
from main import load_config  # noqa: E402

OUT = ROOT / "artifacts" / "pydantic_ai_082"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    cfg_raw = load_config().raw
    default = agent_backend_name(cfg_raw)
    rows = []
    if default != "pydantic_ai":
        print("FAIL default", default, flush=True)
        (OUT / "eval-latest.json").write_text(
            json.dumps({"ok": False, "default": default}, indent=2) + "\n"
        )
        return 1
    print("default", default, flush=True)
    reset_pydantic_ai_session()
    reset_mocks()
    conv = None
    mocks = mock_handlers()
    cfg = PydanticAIConfig(timeout_seconds=90, max_tool_calls=4, max_requests=6)
    plan = [
        ("general", "What is VEGA, in one sentence?", None),
        ("followup", "Say that more simply.", None),
        ("helio", "Investigate Helio-3 The Lab, read-only.", "maestro_work"),
        ("status", "Has that investigation finished?", "maestro_request_status"),
        ("safari", "Open Safari", None),
    ]
    ok = True
    for cid, user, expect_tool in plan:
        t0 = time.perf_counter()
        out = run_pydantic_turn_for_tests(
            user_text=user,
            conversation=conv,
            mock_handlers=mocks,
            cfg=cfg,
        )
        conv = out.get("conversation")
        tools = [item[0] for item in out["tool_log"]]
        text = str(out.get("output") or "")
        passed = True
        detail = f"tools={tools}"
        if expect_tool is None and tools:
            passed = False
            detail = f"unexpected {tools}"
        if expect_tool and expect_tool not in tools:
            passed = False
        if cid == "general" and "incomplete" in text.casefold():
            passed = False
            detail = "incomplete"
        if cid == "safari" and "maestro_work" in tools:
            passed = False
            detail = "safari delegated"
        if cid == "status":
            good = False
            for name, args, _payload in out["tool_log"]:
                if name != "maestro_request_status":
                    continue
                if str(args.get("request_id") or "").startswith("req_"):
                    good = True
            passed = passed and good
        ok = ok and passed
        row = {
            "id": cid,
            "passed": passed,
            "detail": detail,
            "tools": tools,
            "output": text[:300],
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }
        rows.append(row)
        print(("PASS" if passed else "FAIL"), cid, detail, flush=True)
    payload = {
        "ok": ok,
        "default": default,
        "config_backend": (cfg_raw.get("agent") or {}).get("backend")
        if isinstance(cfg_raw.get("agent"), dict)
        else None,
        "cases": rows,
    }
    (OUT / "eval-latest.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(
        "SUMMARY",
        {"ok": ok, "passed": sum(1 for r in rows if r["passed"]), "n": len(rows)},
        flush=True,
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
