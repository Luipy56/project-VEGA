#!/usr/bin/env python3
"""Bounded live smoke: Agent Local + local Ollama (no VEMA mutation)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from context.agent_local_client import (  # noqa: E402
    AgentLocalClient,
    AgentLocalConfig,
    probe_ollama,
)
from context.agent_local_tools import parse_agent_local_action  # noqa: E402


def main() -> int:
    cfg = AgentLocalConfig.from_mapping(
        {
            "model": "qwen3.5:9b",
            "base_url": "http://127.0.0.1:11434",
            "local_only": True,
            "session_persistence": False,
            "timeout_seconds": 120,
            "mode": "ask",
            "runtime_root": str(ROOT / ".runtime" / "agent-local-smoke"),
        },
        project_root=ROOT,
    )
    tags = probe_ollama(cfg.base_url)
    models = [m.get("name") for m in (tags.get("models") or [])]
    print("ollama_models", models)
    client = AgentLocalClient(cfg)
    print("agent_local_version", client.version())
    print("binary", client.binary)
    print("provider_endpoint", client.provider_endpoint)
    cid = client.create_chat()
    print("chat_id", cid)
    t0 = time.perf_counter()
    r1 = client.run_turn(
        "Reply with exactly: LOCAL_INFERENCE_OK",
        chat_id=cid,
    )
    print(
        "turn1",
        {
            "ok": r1.ok,
            "text": (r1.text or "")[:200],
            "ms": round(r1.elapsed_ms, 1),
            "reason": r1.reason,
        },
    )
    r2 = client.run_turn(
        'Return ONLY JSON: {"action":"maestro_work","prompt":'
        '"Check RTF.de status read-only without changes"}',
        chat_id=cid,
    )
    print(
        "turn2",
        {
            "ok": r2.ok,
            "text": (r2.text or "")[:400],
            "ms": round(r2.elapsed_ms, 1),
        },
    )
    action = parse_agent_local_action(r2.text) if r2.ok else None
    print(
        "parsed_action",
        None
        if action is None
        else {"action": action.action, "prompt": (action.prompt or "")[:120]},
    )
    import urllib.request

    ps = json.load(urllib.request.urlopen("http://127.0.0.1:11434/api/ps"))
    print("ollama_ps", [m.get("name") for m in ps.get("models", [])])
    removed = client.clear_ephemeral_sessions()
    print("ephemeral_cleared", removed, "total_s", round(time.perf_counter() - t0, 1))
    ok = r1.ok and "LOCAL_INFERENCE_OK" in (r1.text or "")
    route_ok = action is not None and action.action == "maestro_work"
    print("PASS" if ok else "FAIL_INFERENCE")
    print("ROUTE_OK" if route_ok else "ROUTE_SOFT_FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
