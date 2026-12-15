"""CLI for progressive-intervention PoC scenarios A/B/C."""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from poc.progressive_interventions.harness import (  # noqa: E402
    PocDeps,
    build_agent,
    capture_final_output,
)
from poc.progressive_interventions.speech import MockSpeech  # noqa: E402


OUT = Path(__file__).resolve().parent / "out"


def _load_cfg() -> tuple[str, str, dict]:
    raw = tomllib.loads((ROOT / "config.toml").read_bytes().decode())
    local = ROOT / "config.local.toml"
    if local.is_file():
        loc = tomllib.loads(local.read_bytes().decode())
        # shallow merge tts blocks
        for k, v in loc.items():
            if isinstance(v, dict) and isinstance(raw.get(k), dict):
                raw[k] = {**raw[k], **v}
            else:
                raw[k] = v
    pai = raw.get("pydantic_ai") or {}
    model = str(pai.get("model") or "qwen3.5:9b")
    base = str(pai.get("base_url") or "http://127.0.0.1:11434")
    return model, base, raw


def _trace_dict(tr) -> dict:
    d = asdict(tr)
    d["events"] = [asdict(e) for e in tr.events]
    return d


async def _scenario_a(agent, speech) -> dict:
    deps = PocDeps(tool_delay_s=0.0)
    tr = await capture_final_output(
        scenario="A",
        user="What is Docker?",
        agent=agent,
        deps=deps,
        speech=speech,
        ack_on_tool=True,
    )
    if tr.ack_text:
        tr.notes.append("unexpected_ack_on_fast_answer")
    return _trace_dict(tr)


async def _scenario_b(agent, speech, delay: float) -> dict:
    deps = PocDeps(tool_delay_s=delay)
    tr = await capture_final_output(
        scenario="B",
        user="Check the status of the simulated service.",
        agent=agent,
        deps=deps,
        speech=speech,
        ack_on_tool=True,
    )
    if tr.tool_calls != 1:
        tr.notes.append(f"tool_calls={tr.tool_calls} want 1")
    if not tr.ack_text:
        tr.notes.append("missing_tool_ack")
    if tr.first_intervention_ms is not None and tr.final_ms is not None:
        if tr.first_intervention_ms >= tr.final_ms:
            tr.notes.append("intervention_not_before_final")
    return _trace_dict(tr)


async def _scenario_c(agent, speech) -> dict:
    deps = PocDeps(tool_delay_s=0.0)
    tr = await capture_final_output(
        scenario="C",
        user=(
            "Explain in about eight short English sentences how containers differ "
            "from virtual machines, including kernel sharing, startup time, isolation, "
            "and when a VM is still preferable."
        ),
        agent=agent,
        deps=deps,
        speech=speech,
        ack_on_tool=False,
    )
    # Useful first intervention only if authorized text arrived before final.
    early = [e for e in tr.events if e.kind in {"text_delta", "audio_start"}]
    if not early:
        tr.notes.append("no_incremental_text_before_or_at_final")
    return _trace_dict(tr)


async def main_async(args: argparse.Namespace) -> int:
    import asyncio

    model, base, raw = _load_cfg()
    OUT.mkdir(parents=True, exist_ok=True)
    agent = build_agent(model=model, base_url=base)

    if args.speech == "mock":
        speech_obj = MockSpeech()
        speech = speech_obj
    else:
        from poc.progressive_interventions.speech import make_qwen3_consumer

        speech, _backend = make_qwen3_consumer(raw)
        speech_obj = None

    scenarios = []
    if args.scenario in {"A", "all"}:
        scenarios.append(("A", _scenario_a(agent, speech)))
    if args.scenario in {"B", "all"}:
        scenarios.append(("B", _scenario_b(agent, speech, args.tool_delay)))
    if args.scenario in {"C", "all"}:
        scenarios.append(("C", _scenario_c(agent, speech)))

    report = {
        "pydantic_ai_model": model,
        "base_url": base,
        "speech": args.speech,
        "results": {},
    }
    for name, coro in scenarios:
        print(f"=== scenario {name} ===", flush=True)
        report["results"][name] = await coro
        print(json.dumps(report["results"][name], indent=2)[:2000], flush=True)

    if speech_obj is not None:
        report["mock_speech"] = speech_obj.summary()

    # Recommendation heuristics
    a = report["results"].get("A") or {}
    b = report["results"].get("B") or {}
    c = report["results"].get("C") or {}
    go_notes = []
    if b and b.get("first_intervention_ms") is not None and b.get("tool_calls") == 1:
        go_notes.append("B: tool-start ack before final with one tool call")
    else:
        go_notes.append("B: weak or missing progressive ack")
    if a and not a.get("ack_text"):
        go_notes.append("A: no spurious ack")
    if c and c.get("final_text"):
        go_notes.append("C: long-form final obtained")
        if any("no_incremental" in n for n in (c.get("notes") or [])):
            go_notes.append("C: limited early text before final (FinalResult gating)")

    verdict = "NEEDS DIFFERENT APPROACH"
    if b and b.get("first_intervention_ms") is not None and b.get("tool_calls") == 1:
        if not any("missing_tool_ack" in n for n in (b.get("notes") or [])):
            verdict = "GO"
            if c and any("no_incremental" in n for n in (c.get("notes") or [])):
                verdict = "GO with limits (tool-ack yes; slow-reasoning early prose gated)"
    report["verdict"] = verdict
    report["verdict_notes"] = go_notes

    out_path = OUT / "report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"WROTE {out_path}")
    print("VERDICT:", verdict)
    return 0


def main() -> None:
    import asyncio

    p = argparse.ArgumentParser(description="VEGA progressive intervention PoC")
    p.add_argument("--scenario", choices=["A", "B", "C", "all"], default="all")
    p.add_argument("--speech", choices=["mock", "qwen3"], default="mock")
    p.add_argument("--tool-delay", type=float, default=2.5)
    args = p.parse_args()
    raise SystemExit(asyncio.run(main_async(args)))


if __name__ == "__main__":
    main()
