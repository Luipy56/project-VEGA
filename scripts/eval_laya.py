#!/usr/bin/env python3
"""Rich Laya/Ollaya evaluation for VEGA (raw model vs pipeline).

Does not execute macOS tools. Writes JSON report to --out.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from decision import (  # noqa: E402
    ALL_CHOICES,
    OllayaClient,
    REJECTION_CHOICES,
    SUPPORTED_ACTIONS,
    load_intents,
)
from guards import lexical_reject_reason, remap_new_window_without_cue  # noqa: E402


def lang_of(text: str) -> str:
    # Cheap heuristic for reporting only.
    low = text.lower()
    es_markers = ("á", "é", "í", "ó", "ú", "ñ", "abre", "sube", "baja", "silencia", "muéstrame", "muestrame", "volumen", "ventana", "pon ")
    if any(m in low for m in es_markers):
        return "es"
    return "en"


def top2(probs: dict[str, float]) -> tuple[str | None, float, str | None, float]:
    items = sorted(((k, float(v)) for k, v in probs.items()), key=lambda kv: kv[1], reverse=True)
    if not items:
        return None, 0.0, None, 0.0
    a, pa = items[0]
    if len(items) == 1:
        return a, pa, None, 0.0
    b, pb = items[1]
    return a, pa, b, pb


def apply_temperature(probs: dict[str, float], temperature: float) -> dict[str, float]:
    if temperature <= 0:
        raise ValueError("temperature must be > 0")
    if abs(temperature - 1.0) < 1e-9:
        return dict(probs)
    logs = []
    for k, v in probs.items():
        p = max(float(v), 1e-12)
        logs.append((k, math.log(p) / temperature))
    m = max(x for _, x in logs)
    exps = [(k, math.exp(x - m)) for k, x in logs]
    z = sum(v for _, v in exps) or 1.0
    return {k: v / z for k, v in exps}


def load_rows(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def evaluate(
    client: OllayaClient,
    rows: list[dict[str, Any]],
    *,
    temperature: float = 1.0,
    threshold: float | None = None,
) -> dict[str, Any]:
    thr = client.acceptance_threshold if threshold is None else float(threshold)
    per_intent = defaultdict(lambda: {"n": 0, "raw_ok": 0, "pipe_ok": 0})
    by_lang = defaultdict(lambda: {"supported_n": 0, "raw_ok": 0, "pipe_ok": 0})
    cases = []
    supported_n = 0
    reject_n = 0
    raw_ok = 0
    pipe_ok = 0
    exec_eligible_ok = 0
    rejected_valid = 0
    incorrect_accepted = 0
    false_accept_reject = 0
    latencies = []

    for row in rows:
        text = row.get("text", "")
        expect = row["expect"]
        lang = row.get("lang") or lang_of(text)
        guard = lexical_reject_reason(text)

        # Raw decide (bypass lexical for raw model view when no guard;
        # still record guard for pipeline view).
        t0 = time.perf_counter()
        # Call API directly to get full probabilities even when guards fire.
        body = {
            "model": client.model,
            "state": (text or "").strip() or " ",
            "questions": client.questions,
        }
        raw_choice = None
        raw_p = None
        correct_p = None
        margin = None
        second = None
        second_p = None
        probs = {}
        api_err = None
        server_ms = None
        if not (text or "").strip():
            # Empty: pipeline rejects without API; skip API noise.
            decision_status = "rejected"
            decision_intent = None
            decision_score = None
            decision_reason = "Empty input"
            guard = guard or "Empty input"
        else:
            try:
                payload = client._request("POST", "/api/decide", body)
                latencies.append((time.perf_counter() - t0) * 1000)
                if isinstance(payload.get("eval_duration"), (int, float)):
                    server_ms = float(payload["eval_duration"]) / 1_000_000.0
                ans = (payload.get("answers") or {}).get(client.question_id) or {}
                probs = ans.get("probabilities") or {}
                if temperature != 1.0 and isinstance(probs, dict) and probs:
                    probs = apply_temperature({k: float(v) for k, v in probs.items()}, temperature)
                raw_choice, raw_p, second, second_p = top2({k: float(v) for k, v in probs.items()})
                pipeline_choice = raw_choice
                remapped = remap_new_window_without_cue(raw_choice or "", text)
                if remapped is not None:
                    pipeline_choice = remapped

                if expect in probs:
                    correct_p = float(probs[expect])
                if raw_p is not None and second_p is not None:
                    margin = raw_p - second_p
            except Exception as exc:  # noqa: BLE001
                api_err = str(exc)
                latencies.append((time.perf_counter() - t0) * 1000)

            # Pipeline simulation (mirrors decision.decide + threshold)
            if guard:
                decision_status = "rejected"
                decision_intent = None
                decision_score = None
                decision_reason = guard
            elif api_err:
                decision_status = "error"
                decision_intent = None
                decision_score = None
                decision_reason = api_err
            else:
                pc = locals().get("pipeline_choice", raw_choice)
                # Keep original top mass when demoting *_new_window → *_open.
                score_for_pc = raw_p
                if pc in REJECTION_CHOICES:
                    decision_status = "rejected"
                    decision_intent = pc
                    decision_score = score_for_pc
                    decision_reason = f"Classifier selected {pc}"
                elif pc in SUPPORTED_ACTIONS and score_for_pc is not None and score_for_pc >= thr:
                    decision_status = "accepted"
                    decision_intent = pc
                    decision_score = score_for_pc
                    decision_reason = "Accepted"
                elif pc in SUPPORTED_ACTIONS:
                    decision_status = "rejected"
                    decision_intent = pc
                    decision_score = score_for_pc
                    decision_reason = f"Score {score_for_pc:.4f} below threshold {thr:.2f}"
                else:
                    decision_status = "rejected"
                    decision_intent = pc
                    decision_score = score_for_pc
                    decision_reason = "Unknown/non-action"

        case = {
            "text": text,
            "expect": expect,
            "lang": lang,
            "raw_choice": raw_choice,
            "raw_p": None if raw_p is None else round(raw_p, 4),
            "correct_p": None if correct_p is None else round(correct_p, 4),
            "second": second,
            "second_p": None if second_p is None else round(second_p, 4),
            "margin": None if margin is None else round(margin, 4),
            "guard": guard,
            "threshold_rejected": bool(
                decision_status == "rejected"
                and decision_intent in SUPPORTED_ACTIONS
                and decision_score is not None
                and decision_score < thr
            ),
            "execution_eligible": decision_status == "accepted",
            "final_status": decision_status,
            "final_intent": decision_intent,
            "final_reason": decision_reason,
            "server_eval_ms": None if server_ms is None else round(server_ms, 2),
            "api_err": api_err,
        }
        cases.append(case)

        if expect == "reject":
            reject_n += 1
            if decision_status == "accepted":
                false_accept_reject += 1
        else:
            supported_n += 1
            per_intent[expect]["n"] += 1
            by_lang[lang]["supported_n"] += 1
            is_raw = raw_choice == expect
            is_pipe = decision_status == "accepted" and decision_intent == expect
            if is_raw:
                raw_ok += 1
                per_intent[expect]["raw_ok"] += 1
                by_lang[lang]["raw_ok"] += 1
            if is_pipe:
                pipe_ok += 1
                exec_eligible_ok += 1
                per_intent[expect]["pipe_ok"] += 1
                by_lang[lang]["pipe_ok"] += 1
            else:
                if is_raw and decision_status == "rejected":
                    rejected_valid += 1
                if decision_status == "accepted" and decision_intent != expect:
                    incorrect_accepted += 1

    def rate(n: int, d: int) -> float | None:
        return None if d == 0 else round(n / d, 4)

    summary = {
        "model": client.model,
        "threshold": thr,
        "temperature": temperature,
        "supported_n": supported_n,
        "raw_top_accuracy": rate(raw_ok, supported_n),
        "pipeline_accepted_correct": rate(pipe_ok, supported_n),
        "execution_eligible_correct": rate(exec_eligible_ok, supported_n),
        "rejected_valid_commands": rejected_valid,
        "incorrect_accepted_supported": incorrect_accepted,
        "reject_n": reject_n,
        "false_accepts_on_reject": false_accept_reject,
        "latency_ms_p50": None
        if not latencies
        else round(sorted(latencies)[len(latencies) // 2], 1),
        "latency_ms_mean": None
        if not latencies
        else round(sum(latencies) / len(latencies), 1),
        "per_intent": {
            k: {
                "n": v["n"],
                "raw_ok": v["raw_ok"],
                "pipe_ok": v["pipe_ok"],
                "raw_rate": rate(v["raw_ok"], v["n"]),
                "pipe_rate": rate(v["pipe_ok"], v["n"]),
            }
            for k, v in sorted(per_intent.items())
        },
        "by_lang": {
            k: {
                **v,
                "raw_rate": rate(v["raw_ok"], v["supported_n"]),
                "pipe_rate": rate(v["pipe_ok"], v["supported_n"]),
            }
            for k, v in sorted(by_lang.items())
        },
        "cases": cases,
    }
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", type=Path, required=True)
    ap.add_argument("--intents", type=Path, default=ROOT / "intents.json")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--base-url", default="http://127.0.0.1:11435")
    ap.add_argument("--model", default="laya:multilingual")
    ap.add_argument("--threshold", type=float, default=0.55)
    ap.add_argument("--temperature", type=float, default=1.0)
    args = ap.parse_args()

    catalogue = load_intents(args.intents)
    client = OllayaClient(
        base_url=args.base_url,
        model=args.model,
        timeout_seconds=30.0,
        acceptance_threshold=args.threshold,
        catalogue=catalogue,
    )
    ok, msg = client.reachable()
    if not ok:
        print(f"Ollaya unreachable: {msg}", file=sys.stderr)
        return 2
    rows = load_rows(args.dataset)
    report = evaluate(client, rows, temperature=args.temperature, threshold=args.threshold)
    report["dataset"] = str(args.dataset)
    report["intents"] = str(args.intents)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    slim = {k: v for k, v in report.items() if k != "cases"}
    print(json.dumps(slim, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
