#!/usr/bin/env python3
"""Generate Phase 2B.1.1 offline report + LOC comparison."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
BASELINE_HINT = Path(__file__).resolve().parents[3] / "context"

# Phase 2B.1 (ae6535b) non-blank LOC snapshot for net delta
PRIOR_CORE_LOC = {
    "validate.py": 107,
    "memory.py": 121,
    "assemble.py": 133,
    "operations.py": 50,
    "dispatch.py": 62,
    "core.py": 212,
    "ollama_client.py": 45,
}


def loc(path: Path) -> int:
    if not path.is_file():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def main() -> None:
    core_files = [
        "validate.py",
        "memory.py",
        "assemble.py",
        "operations.py",
        "dispatch.py",
        "core.py",
        "ollama_client.py",
    ]
    core_loc = {f: loc(ROOT / f) for f in core_files}
    prompt_loc = loc(ROOT / "prompts" / "system.txt")
    schema_loc = loc(ROOT / "schema" / "response.schema.json") + loc(
        ROOT / "schema" / "response_only.schema.json"
    )

    product = {
        "pydantic_ai_backend.py": loc(BASELINE_HINT / "pydantic_ai_backend.py"),
        "conversation_session.py": loc(BASELINE_HINT / "conversation_session.py"),
        "prompts/pydantic_ai.md": loc(BASELINE_HINT / "prompts" / "pydantic_ai.md"),
    }

    summary = json.loads((OUT / "offline_test_summary.json").read_text(encoding="utf-8"))
    growth = json.loads((OUT / "growth_realistic.json").read_text(encoding="utf-8"))
    stress = json.loads((OUT / "growth_stress.json").read_text(encoding="utf-8"))

    prior_total = sum(PRIOR_CORE_LOC.values())
    now_total = sum(core_loc.values())
    net = {f: core_loc[f] - PRIOR_CORE_LOC.get(f, 0) for f in core_files}

    tradeoffs = {
        "experimental_strengths": [
            "Host-owned execute_allowed (default False); model never grants execution",
            "Response-only second inference; no double dispatch",
            "Ack/final/failure event surface for MQ/TTS without a second agent loop",
            "Denied/failed ops never publish or store unverified success speech",
            "Cancel checks after provider, before dispatch/publish/history commit",
            "Ollama payload: top-level think=false + num_ctx/num_predict options",
            "Injectable clocks + TemporalBufferAdapter; plain-content compaction",
        ],
        "experimental_risks": [
            "No live model validation — semantic quality unknown",
            "Whether to propose actions still depends on model + prompt",
            "Only one local operation implemented",
            "Ack/final events are callbacks only (not wired to product MQ/TTS)",
            "Maestro / full ops framework postponed",
        ],
        "baseline_strengths": [
            "Proven tool loop, Hooks ambient injection, MQ/TTS integration",
            "Manual UAT 9/9 on baseline memory tag",
            "Rich tool surface already wired for Maestro later",
        ],
        "baseline_risks": [
            "Compaction estimator inflation (Phase 2A.1 audit)",
            "Larger instruction + agent framework surface",
            "Keyword Mac preflight still exists in product path (not in Core)",
        ],
        "preference": None,
        "note": "Do not hardcode a winner. Objective trade-offs only.",
    }

    report = f"""# Phase 2B.1.1 — Minimal Core correctness review (offline)

Branch: `vega/v1-phase2b-harness`  
Prior Core: `ae6535b`  
Baseline preserved: `vega-v1-baseline-memory-1`  
Live inference: **no**. TTS execution: **no**. Production integration: **no**.

## Correctness fixes

1. **Authorization** — `execute_allowed` defaults False; host-only gate; ambient/model never grant it.
2. **Second inference** — response-only schema; actions rejected; ops dispatched at most once.
3. **Speech + action** — optional `ack` then verified `final` via `on_event` (no extra agent loop).
4. **Preview / failed ops** — no unverified success publish/history; structured failure info.
5. **Cancellation** — rechecked after provider, before dispatch/publish/commit.
6. **Ollama client** — top-level `think=false`; `options.temperature/num_ctx/num_predict`; measured_usage.
7. **Memory / compaction** — injectable clocks; turn markers; full budget inputs; oversized request fail-closed.

## Offline tests

```
tests_run: {summary['tests_run']}
failures: {summary['failures']}
errors: {summary['errors']}
ok: {summary['ok']}
```

Includes prior coverage plus regression for all findings above.
UAT 14+9 replay uses **fixture JSON** (not model success). Both fixture files ship in the outbound ZIP.

## Context growth (realistic budget 32768)

```
N    hist_msgs  plain_chars  est_tokens  ops_ids
"""
    for g in growth:
        report += (
            f"{g['n']:<4} {g['history_messages']:<10} {g['plain_chars']:<12} "
            f"{g['est_tokens']:<10} {len(g['ops_ids'])}\n"
        )
    report += f"""```

Stress (artificially reduced budget — labelled): compact_events={stress['compact_events']}, hist={stress['history_messages']}, ops={stress['ops_ids']}

## LOC / complexity

### Experimental core (non-blank LOC) + net vs ae6535b

```
"""
    for f, n in core_loc.items():
        report += f"{f:<22} {n:<6} (net {net[f]:+d})\n"
    report += f"{'prompts/system.txt':<22} {prompt_loc}\n"
    report += f"{'schema JSON lines':<22} {schema_loc}\n"
    report += f"{'TOTAL core files':<22} {now_total + prompt_loc + schema_loc}\n"
    report += f"{'core py net vs 2B.1':<22} {now_total - prior_total:+d}\n"
    report += """```

### Baseline reference files (product, for scale only)

```
"""
    for f, n in product.items():
        report += f"{f:<28} {n}\n"
    report += f"""```

## Trade-offs (no hardcoded winner)

### Experimental strengths
"""
    for x in tradeoffs["experimental_strengths"]:
        report += f"- {x}\n"
    report += "\n### Experimental risks / limitations\n"
    for x in tradeoffs["experimental_risks"]:
        report += f"- {x}\n"
    report += "\n### Baseline strengths\n"
    for x in tradeoffs["baseline_strengths"]:
        report += f"- {x}\n"
    report += "\n### Baseline risks\n"
    for x in tradeoffs["baseline_risks"]:
        report += f"- {x}\n"
    report += """
## Remaining limitations

- Semantic quality of qwen3.5:9b with this prompt/schema is **unproven** (no live calls).
- Action **proposal** quality still depends on the model (host only gates execution).
- Multi-action dependency chaining not implemented.
- `on_event` is not wired to product MQ/TTS yet.
- No GUI / Maestro / production integration.

## Deliverables map

- Source: this directory
- UAT fixtures: `../fixtures/uat_14_turns.json`, `../fixtures/uat_9_turns.json`
- Example Ollama payload: `out/example_ollama_payload.json`
- Offline summary: `out/offline_test_summary.json`
- Architecture (incl. auth boundary): `ARCHITECTURE.md`

Wait for review before live testing or integration.
"""
    (OUT / "REPORT.md").write_text(report, encoding="utf-8")
    (OUT / "tradeoffs.json").write_text(json.dumps(tradeoffs, indent=2) + "\n", encoding="utf-8")
    (OUT / "loc.json").write_text(
        json.dumps(
            {
                "core": core_loc,
                "prior_ae6535b": PRIOR_CORE_LOC,
                "net_vs_ae6535b": net,
                "product_ref": product,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(report)


if __name__ == "__main__":
    main()
