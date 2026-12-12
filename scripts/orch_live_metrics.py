#!/usr/bin/env python3
"""Optional homemac live metrics for VEGA LLM orchestration (FEAT 2506).

Runs a small fixture set through ``orchestrate_llm_query`` against loopback
Ollama. Records latency, prompt/eval token counts when present, first-pass
complete rate, and rough chars-per-token. Never invents targets — print /
write measured numbers only.

Usage:
  .venv/bin/python scripts/orch_live_metrics.py
  .venv/bin/python scripts/orch_live_metrics.py --out docs/_orch_live_raw.json

Does not touch Always Listening or Laya decide. Exits non-zero if Ollama is
unreachable or no model is configured.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from context.buffer import ContextConfig, TemporalBuffer  # noqa: E402
from context.llm_response import STATUS_COMPLETE  # noqa: E402
from context.ollama_client import OllamaClient, OllamaConfig  # noqa: E402
from context.orchestrate import (  # noqa: E402
    clear_orchestration_conversation,
    orchestrate_llm_query,
)
from context.retrieve import DEFAULT_ESTIMATED_CHARS_PER_TOKEN  # noqa: E402

try:
    import tomllib  # py311+
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore


@dataclass
class FixtureResult:
    id: str
    ok: bool
    status: str | None
    iterations: int
    elapsed_ms: float
    prompt_chars: int
    prompt_eval_count: int | None
    eval_count: int | None
    chars_per_token_est: float | None
    reason: str
    answer_preview: str = ""


@dataclass
class Report:
    model: str
    base_url: str
    started_at: float
    finished_at: float = 0.0
    first_pass_complete_rate: float | None = None
    fixtures: list[FixtureResult] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _load_ollama_config() -> OllamaConfig:
    path = ROOT / "config.toml"
    raw: dict[str, Any] = {}
    if path.is_file():
        with path.open("rb") as fh:
            data = tomllib.load(fh)
        raw = dict(data.get("context") or {})
    return OllamaConfig.from_mapping(raw)


def _token_counts(raw: dict[str, Any] | None) -> tuple[int | None, int | None]:
    if not isinstance(raw, dict):
        return None, None
    prompt = raw.get("prompt_eval_count")
    eval_c = raw.get("eval_count")
    try:
        p = int(prompt) if prompt is not None else None
    except (TypeError, ValueError):
        p = None
    try:
        e = int(eval_c) if eval_c is not None else None
    except (TypeError, ValueError):
        e = None
    return p, e


def _fill_ambient(buf: TemporalBuffer, clock: dict[str, float]) -> None:
    lines = [
        "unrelated morning chatter about the weather",
        "deploy the edge router tonight after freeze",
        "rollback steps: revert helm chart and drain",
        "I've lost my train of thought.",
    ]
    for i, text in enumerate(lines):
        clock["t"] = 1_000.0 + i * 30.0
        # Skip first line's hard_gap by clustering last three near query time.
        if i == 0:
            clock["t"] = 100.0
        buf.append(text, engine="live-metrics", ts=clock["t"])
    clock["t"] = 1_000.0 + 90.0


def _run_fixtures(client: OllamaClient) -> Report:
    report = Report(
        model=client.model,
        base_url=client.base_url,
        started_at=time.time(),
        notes=[
            "Measured only — do not invent latency/token SLOs from this file.",
            f"DEFAULT_ESTIMATED_CHARS_PER_TOKEN = {DEFAULT_ESTIMATED_CHARS_PER_TOKEN}",
        ],
    )
    clear_orchestration_conversation()
    clock = {"t": 1000.0}

    def now() -> float:
        return clock["t"]

    buf = TemporalBuffer(
        ContextConfig(
            enabled=True,
            hard_gap_seconds=120.0,
            retention_seconds=1800.0,
            min_fragments=2,
            target_context_chars=1200,
            max_initial_context_chars=4000,
        ),
        clock=now,
    )
    _fill_ambient(buf, clock)

    fixtures: list[tuple[str, str, TemporalBuffer | None]] = [
        ("general_en", "explain transformers briefly", buf),
        ("recall_en", "what was I saying", buf),
        ("general_es", "explica qué es un transformer", buf),
        ("recall_es", "qué estaba diciendo", buf),
        ("empty_recall", "what was I saying", TemporalBuffer(ContextConfig(enabled=True))),
    ]

    first_pass_hits = 0
    first_pass_n = 0

    for fid, query, buffer in fixtures:
        t0 = time.perf_counter()
        got = orchestrate_llm_query(buffer, query, client=client)
        wall_ms = (time.perf_counter() - t0) * 1000.0
        prompt_chars = len(got.prompt_context or "")
        p_tok, e_tok = _token_counts(got.raw)
        cpt: float | None = None
        if p_tok and p_tok > 0 and prompt_chars > 0:
            cpt = prompt_chars / float(p_tok)
        if got.ok and got.status == STATUS_COMPLETE:
            first_pass_n += 1
            if got.iterations == 1:
                first_pass_hits += 1
        elif got.ok:
            first_pass_n += 1
        report.fixtures.append(
            FixtureResult(
                id=fid,
                ok=got.ok,
                status=got.status,
                iterations=got.iterations,
                elapsed_ms=round(got.elapsed_ms or wall_ms, 2),
                prompt_chars=prompt_chars,
                prompt_eval_count=p_tok,
                eval_count=e_tok,
                chars_per_token_est=round(cpt, 3) if cpt is not None else None,
                reason=got.reason,
                answer_preview=(got.text or "")[:160],
            )
        )

    # Follow-up needs a prior turn from a completed general ask.
    clear_orchestration_conversation()
    prior = orchestrate_llm_query(buf, "explain transformers briefly", client=client)
    follow = orchestrate_llm_query(buf, "explain that better", client=client)
    for fid, got in (("prior_general", prior), ("followup", follow)):
        p_tok, e_tok = _token_counts(got.raw)
        prompt_chars = len(got.prompt_context or "")
        cpt = (
            prompt_chars / float(p_tok)
            if p_tok and p_tok > 0 and prompt_chars > 0
            else None
        )
        if got.ok:
            first_pass_n += 1
            if got.status == STATUS_COMPLETE and got.iterations == 1:
                first_pass_hits += 1
        report.fixtures.append(
            FixtureResult(
                id=fid,
                ok=got.ok,
                status=got.status,
                iterations=got.iterations,
                elapsed_ms=round(got.elapsed_ms, 2),
                prompt_chars=prompt_chars,
                prompt_eval_count=p_tok,
                eval_count=e_tok,
                chars_per_token_est=round(cpt, 3) if cpt is not None else None,
                reason=got.reason,
                answer_preview=(got.text or "")[:160],
            )
        )

    report.finished_at = time.time()
    if first_pass_n:
        report.first_pass_complete_rate = round(first_pass_hits / first_pass_n, 3)
    clear_orchestration_conversation()
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional JSON path for raw measured report",
    )
    args = parser.parse_args()

    cfg = _load_ollama_config()
    client = OllamaClient.from_config(cfg)
    health = client.health()
    if not health.ok:
        print(f"Ollama unavailable: {health.detail}", file=sys.stderr)
        return 2
    if client.model not in health.models and health.models:
        # Soft warning — some installs list tags differently.
        print(
            f"warning: model {client.model!r} not in tags list "
            f"({len(health.models)} models reported)",
            file=sys.stderr,
        )

    report = _run_fixtures(client)
    payload = asdict(report)
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"wrote {args.out}", file=sys.stderr)

    failures = [f for f in report.fixtures if not f.ok]
    if failures:
        print(f"{len(failures)} fixture(s) failed transport/parse", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
