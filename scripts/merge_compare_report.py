#!/usr/bin/env python3
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "backend_compare"
files = {
    "A1": OUT / "compare-20261213T154355Z.json",
    "A0": OUT / "compare-20261213T154504Z.json",
    "B": OUT / "compare-20261213T154641Z.json",
}


def main() -> None:
    merged = {
        "variants": {},
        "baseline_ref": "artifacts/agent_local_harness/results-20261213T152153Z.json",
    }
    rows = []
    work_stats = {}
    for name, path in files.items():
        data = json.loads(path.read_text(encoding="utf-8"))
        merged["variants"][name] = data
        for row in data["summary"]["by_variant"]:
            rows.append(row)
        work = [
            c
            for c in data["cases"]
            if c["test_id"].endswith(
                (
                    "sel_rtf",
                    "sel_helio",
                    "sel_held_nexus",
                    "sel_held_amvara",
                    "sel_held_indirect",
                )
            )
        ]
        work_stats[name] = {
            "n": len(work),
            "pass": sum(1 for c in work if c["passed"]),
        }

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [
        "# A0 / A1 / B comparison report (bounded)",
        "",
        f"Generated: {stamp}",
        "Baseline 57-case suite retained (not overwritten).",
        "",
        "## Resource notes",
        "- Sequential backends; one inference at a time.",
        "- Thermal: `pmset -g therm` reported no thermal/performance warning during runs.",
        "- Full 57-case suite not re-run (Mac thermal caution from prior eval).",
        "",
        "## Focused results",
        "",
        "```",
        f"{'variant':8} {'pass':>4} {'fail':>4} {'skip':>4} {'med_ms':>8} {'p95_ms':>8}",
    ]
    for row in rows:
        lines.append(
            f"{row['variant']:8} {row['passed']:4d} {row['failed']:4d} "
            f"{row['not_executed']:4d} {row['median_ms']:8.1f} {row['p95_ms']:8.1f}"
        )
    lines.append("```")
    lines.extend(
        [
            "",
            "### maestro_work subset (5 project-investigation prompts)",
        ]
    )
    for k, v in work_stats.items():
        lines.append(f"- **{k}**: {v['pass']}/{v['n']}")
    lines.extend(
        [
            "",
            "### Tool-result memory",
            "- **A0/A1**: fail as-shipped (no writeback into Agent Local).",
            "- **B (Pydantic AI)**: **PASS** — follow-up called `maestro_request_status` with `req_test_001`.",
            "",
            "### Session text memory (B)",
            "- **PASS** marker recall via Pydantic AI message history.",
            "",
            "## Recommendation",
            "",
            "Winner depends on priority:",
            "",
            "- **Tool-result memory / multi-turn tool continuity:** **B (Pydantic AI)**.",
            "- **Named-project `maestro_work` routing (this bounded set):** **A0/A1 (Agent Local)** "
            "ahead of B (B often chose list/status or clarified on held-out names).",
            "- **Prompt-only uplift:** A1 reduces workspace-search language vs A0; "
            "overall pass counts similar on this small set — adopt A1 for clearer VEGA identity.",
            "",
            "### Production stance",
            "1. Keep default backend `agent_local` (do **not** auto-promote `pydantic_ai`).",
            "2. Set `[agent_local] prompt_variant = \"a1\"` (A0 retained as `agent_local_a0.md`).",
            "3. Keep `pydantic_ai` experimental until held-out `maestro_work` routing improves.",
            "4. Rollback: `backend = \"ollama_structured\"` or `prompt_variant = \"a0\"`.",
            "",
            "## Known limitations",
            "- Agent Local still lacks tool-result writeback.",
            "- Pydantic AI still sometimes picks list_sessions for unfamiliar project names.",
            "- Bounded eval only; not a claim of universal reliability.",
            "",
        ]
    )
    report = "\n".join(lines)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "COMPARE-REPORT.md").write_text(report, encoding="utf-8")
    (OUT / "compare-merged-latest.json").write_text(
        json.dumps({"work_stats": work_stats, **merged}, indent=2), encoding="utf-8"
    )
    (ROOT / "docs" / "agent_backends_comparison.md").write_text(report, encoding="utf-8")
    print(report)
    print("work_stats", work_stats)


if __name__ == "__main__":
    main()
