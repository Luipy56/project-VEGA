#!/usr/bin/env python3
"""Sequential Pydantic AI lifecycle eval (local Qwen, mocked VEMA)."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("VEGA_VEMA_MOCK", "1")
os.environ.setdefault("VEGA_TEST_MODE", "1")

from context.conversation_session import (  # noqa: E402
    SessionConfig,
    maybe_compact,
    reset_session_for_tests,
)
from context.pydantic_ai_backend import (  # noqa: E402
    PydanticAIConfig,
    reset_pydantic_ai_session,
    run_pydantic_turn_for_tests,
)
from context.vema_mocks import mock_handlers, reset_mocks  # noqa: E402

OUT = ROOT / "artifacts" / "pydantic_ai_084"


def _tools(log: list) -> list[str]:
    return [item[0] for item in log]


def _ok_json(out: str) -> bool:
    try:
        obj = json.loads(out)
    except json.JSONDecodeError:
        return False
    return isinstance(obj, dict) and obj.get("ok") is True


def score(case_id: str, output: str, log: list, extra: dict) -> tuple[bool, str]:
    names = _tools(log)
    text = (output or "").strip()
    low = text.casefold()
    if case_id == "followup":
        if not text:
            return False, "empty"
        if names:
            return False, f"tools={names}"
        return True, "follow-up"
    if case_id == "helio":
        if "maestro_work" not in names:
            return False, f"tools={names}"
        return True, "delegated"
    if case_id == "status":
        if "maestro_request_status" not in names:
            return False, f"tools={names}"
        return True, "status"
    if case_id == "after_reset":
        if "maestro_request_status" in names:
            return False, "used old request id after reset"
        return True, "fresh session"
    if case_id == "compact_unit":
        if extra.get("messages_after", 99) >= extra.get("messages_before", 0):
            return False, "did not compact"
        if extra.get("split_pair"):
            return False, "split tool pair"
        return True, "compacted"
    return bool(text), "text"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    cfg = PydanticAIConfig()
    handlers = mock_handlers()
    rows: list[dict] = []
    conv = None

    cases = [
        ("followup", "My favorite number is 17. What is it?"),
        ("helio", "Investigate Helio-3."),
        ("status", "Has that investigation finished?"),
    ]
    for case_id, prompt in cases:
        t0 = time.perf_counter()
        result = run_pydantic_turn_for_tests(
            user_text=prompt,
            conversation=conv,
            mock_handlers=handlers,
            cfg=cfg,
        )
        conv = result["conversation"]
        elapsed = (time.perf_counter() - t0) * 1000.0
        ok, why = score(case_id, result["output"], result["tool_log"], {})
        rows.append(
            {
                "id": case_id,
                "ok": ok,
                "why": why,
                "ms": round(elapsed, 1),
                "tools": _tools(result["tool_log"]),
                "out": (result["output"] or "")[:240],
            }
        )

    reset_pydantic_ai_session()
    t0 = time.perf_counter()
    result = run_pydantic_turn_for_tests(
        user_text="Has that investigation finished?",
        conversation=None,
        mock_handlers=handlers,
        cfg=cfg,
    )
    elapsed = (time.perf_counter() - t0) * 1000.0
    ok, why = score("after_reset", result["output"], result["tool_log"], {})
    rows.append(
        {
            "id": "after_reset",
            "ok": ok,
            "why": why,
            "ms": round(elapsed, 1),
            "tools": _tools(result["tool_log"]),
            "out": (result["output"] or "")[:240],
        }
    )

    class _ToolPart:
        pass

    def _user(text: str):
        return SimpleNamespace(kind="user", parts=[text])

    def _tool():
        return SimpleNamespace(kind="tool-call", parts=[_ToolPart()])

    def _tres():
        return SimpleNamespace(kind="tool-result", parts=[_ToolPart()])

    blob = "padding " * 80
    msgs = [_user(blob) for _ in range(10)]
    msgs[3:3] = [_tool(), _tres()]
    before = len(msgs)
    compacted = maybe_compact(
        SimpleNamespace(messages=msgs, conversation_id="eval"),
        cfg=SessionConfig(num_ctx=180, compact_high=0.5, compact_low=0.3, keep_recent_turns=2),
        summarizer=lambda t: "older turns",
    )
    kinds = [getattr(m, "kind", "") for m in compacted.messages]
    split = "tool-result" in kinds and "tool-call" not in kinds
    ok, why = score(
        "compact_unit",
        "ok",
        [],
        {
            "messages_before": before,
            "messages_after": len(compacted.messages),
            "split_pair": split,
        },
    )
    rows.append(
        {
            "id": "compact_unit",
            "ok": ok,
            "why": why,
            "ms": 0,
            "tools": [],
            "out": f"before={before} after={len(compacted.messages)}",
        }
    )

    passed = sum(1 for r in rows if r["ok"])
    report = {"passed": passed, "total": len(rows), "rows": rows}
    (OUT / "lifecycle.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
