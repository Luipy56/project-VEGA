#!/usr/bin/env python3
"""Extract UAT fixtures from phase1-acceptance conversation.jsonl."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path("/Users/luipy/Repos/project-VEGA-v1-phase1-memory")
SRC = ROOT / "logs/phase1-acceptance/2026-12-16/conversation.jsonl"
OUT = ROOT / "experiments/phase2b/fixtures"

WANTED = {
    "phase1-20261216-185620": "uat_14_turns.json",
    "phase1-20261216-194134": "uat_9_turns.json",
}

rows = [json.loads(l) for l in SRC.read_text(encoding="utf-8").splitlines() if l.strip()]
by: dict[str, list] = {k: [] for k in WANTED}
for r in rows:
    rid = r.get("run_id")
    if rid in WANTED and r.get("event") == "conversation.exchange":
        by[rid].append(
            {
                "user": r.get("user_said") or "",
                "assistant": r.get("assistant_said") or "",
                "ts": r.get("ts"),
                "source": "measured_uat_transcript",
            }
        )

# Deterministic ambient fixtures where transcript lacked Always Listening text.
# Marked simulated — used only for ambient packing comparisons.
AMBIENT = {
    "phase1-20261216-185620": [
        {"after_turn": 0, "text": "someone nearby said the favorite color might be red", "source": "simulated_ambient_fixture"},
        {"after_turn": 10, "text": "ambient chatter about changing the favorite color to orange", "source": "simulated_ambient_fixture"},
    ],
    "phase1-20261216-194134": [
        {"after_turn": 0, "text": "earlier ambient: favorite color is red", "source": "simulated_ambient_fixture"},
    ],
}

# Synthetic Maestro ops events for identifier preservation tests (simulated).
OPS = {
    "phase1-20261216-185620": [
        {
            "after_turn": 8,
            "tool_result": {
                "ok": True,
                "request_id": "req_uat185620_macram",
                "session_ref": "vs_uat185620_aaa",
                "client_request_id": "cr_uat185620_001",
            },
            "source": "simulated_ops_fixture",
        }
    ],
    "phase1-20261216-194134": [
        {
            "after_turn": 3,
            "tool_result": {
                "ok": True,
                "request_id": "req_uat194134_memcheck",
                "session_ref": "vs_uat194134_bbb",
                "client_request_id": "cr_uat194134_001",
            },
            "source": "simulated_ops_fixture",
        }
    ],
}

OUT.mkdir(parents=True, exist_ok=True)
index = []
for rid, fname in WANTED.items():
    payload = {
        "run_id": rid,
        "turns": by[rid],
        "ambient_fixtures": AMBIENT[rid],
        "ops_fixtures": OPS[rid],
        "notes": "assistant replies are measured UAT transcripts; ambient/ops extras are simulated fixtures",
    }
    (OUT / fname).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    index.append({"run_id": rid, "file": fname, "turns": len(by[rid])})
    print(rid, len(by[rid]))

(OUT / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
print("wrote", OUT)
