#!/usr/bin/env python3
"""Offline eval for top-level Laya intent routes (FEAT 2501 binary: local_tool|llm|unknown).

Does **not** call Ollaya or Ollama. For ``local_tool`` rows, simulates a Laya
accept so the mapping accepted→local_tool is checked. All other labels use the
post-reject heuristic classifier only (no threshold changes).

Usage:
  .venv/bin/python scripts/eval_laya_routes.py
  .venv/bin/python scripts/eval_laya_routes.py --split heldout
  .venv/bin/python scripts/eval_laya_routes.py --dataset tests/eval_laya_routes.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.intent_route import (  # noqa: E402
    ROUTE_LOCAL_TOOL,
    classify_top_level_route,
)

DEFAULT_DATASET = ROOT / "tests" / "eval_laya_routes.jsonl"


def _load(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def _predict(row: dict) -> str:
    text = str(row.get("text") or "")
    expect = str(row.get("expect_route") or "")
    if expect == ROUTE_LOCAL_TOOL:
        # Tool path: Laya accept mapping (thresholds unchanged / not re-tuned here).
        got = classify_top_level_route(
            text,
            laya_accepted=True,
            laya_intent="chrome_open",
            laya_score=0.9,
            laya_reason="ok",
        )
        return got.route
    got = classify_top_level_route(
        text,
        laya_accepted=False,
        laya_intent=None,
        laya_score=0.1,
        laya_reason="unknown",
    )
    return got.route


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DEFAULT_DATASET,
        help="JSONL with text/expect_route/lang/split",
    )
    parser.add_argument(
        "--split",
        choices=("all", "train", "heldout"),
        default="all",
        help="Filter by split field",
    )
    args = parser.parse_args()
    rows = _load(args.dataset)
    if args.split != "all":
        rows = [r for r in rows if r.get("split") == args.split]
    if not rows:
        print("No rows to evaluate", file=sys.stderr)
        return 2

    confusion: dict[str, Counter[str]] = defaultdict(Counter)
    misses: list[tuple[str, str, str]] = []
    ok = 0
    for row in rows:
        expect = str(row.get("expect_route") or "")
        pred = _predict(row)
        confusion[expect][pred] += 1
        if pred == expect:
            ok += 1
        else:
            misses.append((str(row.get("text")), expect, pred))

    total = len(rows)
    acc = ok / total if total else 0.0
    print(f"dataset={args.dataset}")
    print(f"split={args.split} n={total} correct={ok} accuracy={acc:.3f}")
    print("per-expect recall:")
    for expect in sorted(confusion):
        row_n = sum(confusion[expect].values())
        hit = confusion[expect][expect]
        print(f"  {expect}: {hit}/{row_n} ({hit / row_n:.3f})")
    if misses:
        print(f"misses ({len(misses)}):")
        for text, expect, pred in misses[:40]:
            print(f"  expect={expect} pred={pred} text={text!r}")
        if len(misses) > 40:
            print(f"  … {len(misses) - 40} more")
    return 0 if acc >= 0.85 else 1


if __name__ == "__main__":
    raise SystemExit(main())
