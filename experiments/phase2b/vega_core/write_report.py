#!/usr/bin/env python3
"""Generate Phase 2B.1 offline report + LOC comparison."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
BASELINE_HINT = Path(__file__).resolve().parents[3] / "context"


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
    schema_loc = loc(ROOT / "schema" / "response.schema.json")

    product = {
        "pydantic_ai_backend.py": loc(BASELINE_HINT / "pydantic_ai_backend.py"),
        "conversation_session.py": loc(BASELINE_HINT / "conversation_session.py"),
        "prompts/pydantic_ai.md": loc(BASELINE_HINT / "prompts" / "pydantic_ai.md"),
    }

    summary = json.loads((OUT / "offline_test_summary.json").read_text(encoding="utf-8"))
    growth = json.loads((OUT / "growth_realistic.json").read_text(encoding="utf-8"))
    stress = json.loads((OUT / "growth_stress.json").read_text(encoding="utf-8"))

    tradeoffs = {
        "experimental_strengths": [
            "Single JSON contract; fail-closed validation; no raw JSON to TTS",
            "Plain-content compaction (no object-repr inflation)",
            "Clear conversation / ambient / ops separation",
            "Stdlib-only harness; native Ollama structured output path ready",
            "No keyword Mac forcing; actions only via validated schema",
        ],
        "experimental_risks": [
            "No live model validation in this phase — semantic quality unknown",
            "Second inference after ops not exercised with a real model",
            "Only one local operation implemented",
            "Streaming / progressive speech not implemented",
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

    report = f"""# Phase 2B.1 — Minimal VEGA Core Prototype (offline)

Branch: `vega/v1-phase2b-harness`  
Baseline preserved: `vega-v1-baseline-memory-1`  
Live inference: **no**. TTS execution: **no**. Production integration: **no**.

## What was built

Isolated harness at `experiments/phase2b/vega_core/`:

- Editable system prompt (GO verbatim)
- Formal JSON schema (`speech` / `display` / `actions`)
- Fail-closed validator + dispatch
- Conversation / ambient / ops memory separation
- Plain-content context assembly + compaction
- Read-only `system_status` operation (mock in offline tests; product collector optional)
- Ollama client stub for future live UAT (`format=schema`, `think=false`, `temperature=0`)

## Offline tests

```
tests_run: {summary['tests_run']}
failures: {summary['failures']}
errors: {summary['errors']}
ok: {summary['ok']}
```

Covered: schema validation, speech/display/action/silent paths, ambient non-authorization,
UAT 14+9 replay with **fixture JSON** (not model success), compaction + ops ID survival,
cancellation, preview deny, growth curves.

Data classes are labelled in test outputs (`uat_replay_fixture`, `synthetic_growth`, etc.).

## Context growth (realistic budget 32768)

```
N    hist_msgs  plain_chars  est_tokens  ops_ids
"""
    for g in growth:
        report += f"{g['n']:<4} {g['history_messages']:<10} {g['plain_chars']:<12} {g['est_tokens']:<10} {len(g['ops_ids'])}\n"
    report += f"""```

Stress (artificially reduced budget — labelled): compact_events={stress['compact_events']}, hist={stress['history_messages']}, ops={stress['ops_ids']}

## LOC / complexity

### Experimental core (non-blank LOC)

```
"""
    for f, n in core_loc.items():
        report += f"{f:<22} {n}\n"
    report += f"{'prompts/system.txt':<22} {prompt_loc}\n"
    report += f"{'schema JSON lines':<22} {schema_loc}\n"
    report += f"{'TOTAL core files':<22} {sum(core_loc.values()) + prompt_loc + schema_loc}\n"
    report += """```

### Baseline reference files (product, for scale only)

```
"""
    for f, n in product.items():
        report += f"{f:<28} {n}\n"
    report += f"""```

## Dependency comparison

| | Baseline product path | VEGA Core experiment |
| --- | --- | --- |
| Agent framework | Pydantic AI | None |
| Structured output | Tool-calling agent | Ollama `format=schema` |
| Harness deps | pydantic-ai + providers | Python stdlib |
| Local ops | Multiple Mac tools + keyword preflight | `system_status` via schema only |
| Maestro | Client present (optional) | Postponed |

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
- Multi-action dependency chaining not implemented (only independent sequential dispatch).
- No GUI/MQ/TTS wiring in the experiment.
- No Maestro operations.

## Deliverables map

- Source: this directory
- Example Ollama payload: `out/example_ollama_payload.json`
- Offline summary: `out/offline_test_summary.json`
- Architecture: `ARCHITECTURE.md`
- Integration/UAT proposal: `INTEGRATION.md`

Wait for review before live testing or integration.
"""
    (OUT / "REPORT.md").write_text(report, encoding="utf-8")
    (OUT / "tradeoffs.json").write_text(json.dumps(tradeoffs, indent=2) + "\n", encoding="utf-8")
    (OUT / "loc.json").write_text(
        json.dumps({"core": core_loc, "product_ref": product}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(report)


if __name__ == "__main__":
    main()
