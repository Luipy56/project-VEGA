#!/usr/bin/env python3
"""Repeat Qwen alone vs Qwen-during-RVC throughput (controlled)."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))
LAB = Path.home() / "Library/Caches/vega-voice-lab"
SAMPLES = LAB / "samples"
BENCH = LAB / "bench"
BENCH.mkdir(parents=True, exist_ok=True)


def ollama(body: dict) -> dict:
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=data,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read().decode())


def tok_s(result: dict) -> float | None:
    c = result.get("eval_count") or 0
    d = result.get("eval_duration") or 0
    if c and d:
        return round(c / (d / 1e9), 2)
    return None


def mem() -> dict:
    pagesize = int(subprocess.check_output(["pagesize"], text=True).strip())
    vals = {}
    for line in subprocess.check_output(["vm_stat"], text=True).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        try:
            vals[k.strip()] = int(v.strip().rstrip("."))
        except ValueError:
            pass

    def mb(key):
        return round(vals[key] * pagesize / 1024 / 1024, 1) if key in vals else None

    return {
        "free_mb": mb("Pages free"),
        "wired_mb": mb("Pages wired down"),
        "compressor_mb": mb("Pages occupied by compressor"),
        "swap": subprocess.check_output(["sysctl", "-n", "vm.swapusage"], text=True).strip(),
    }


PROMPT = (
    "Write three short sentences about local voice synthesis on Apple Silicon. "
    "No markdown."
)


def gen() -> dict:
    return ollama(
        {
            "model": "qwen3.5:9b",
            "prompt": PROMPT,
            "stream": False,
            "keep_alive": "30m",
            "options": {"num_predict": 120},
        }
    )


def main() -> int:
    from context.tts_rvc import get_rvc_holder, reset_rvc_for_tests, rvc_config

    src = SAMPLES / "en_short_say.wav"
    if not src.is_file():
        raise SystemExit(f"missing {src}")
    cfg = rvc_config({"tts_rvc": {"enabled": True}})
    reset_rvc_for_tests()
    holder = get_rvc_holder()
    holder.ensure(cfg)
    # warm convert
    out_warm = BENCH / "repeat_warm.wav"
    holder.convert_file(cfg, inp=src, out=out_warm)

    # prime qwen
    gen()

    alone_runs = []
    for i in range(3):
        r = gen()
        alone_runs.append(
            {
                "tok_s": tok_s(r),
                "eval_count": r.get("eval_count"),
                "eval_duration_ns": r.get("eval_duration"),
            }
        )
        time.sleep(0.5)

    during_runs = []
    for i in range(3):
        box: dict = {}

        def run_gen():
            box["r"] = gen()

        th = threading.Thread(target=run_gen, daemon=True)
        th.start()
        time.sleep(0.1)
        t0 = time.perf_counter()
        infer = holder.convert_file(
            cfg, inp=src, out=BENCH / f"repeat_during_{i}.wav"
        )
        wall = time.perf_counter() - t0
        th.join(timeout=180)
        r = box.get("r") or {}
        during_runs.append(
            {
                "tok_s": tok_s(r),
                "eval_count": r.get("eval_count"),
                "eval_duration_ns": r.get("eval_duration"),
                "rvc_infer_s": round(infer, 3),
                "rvc_wall_s": round(wall, 3),
                "error": r.get("error"),
            }
        )
        time.sleep(0.5)

    def avg(rows, key):
        vals = [x[key] for x in rows if isinstance(x.get(key), (int, float))]
        return round(sum(vals) / len(vals), 2) if vals else None

    alone_avg = avg(alone_runs, "tok_s")
    during_avg = avg(during_runs, "tok_s")
    drop_pct = None
    if alone_avg and during_avg:
        drop_pct = round(100.0 * (alone_avg - during_avg) / alone_avg, 1)

    report = {
        "version": "0.0.103",
        "pre_mem": mem(),
        "alone_runs": alone_runs,
        "during_rvc_runs": during_runs,
        "alone_avg_tok_s": alone_avg,
        "during_avg_tok_s": during_avg,
        "drop_pct": drop_pct,
        "rvc_infer_avg_s": avg(during_runs, "rvc_infer_s"),
        "post_mem": mem(),
        "note": (
            "Same prompt/num_predict=120; RVC warm; Qwen keep_alive=30m; "
            "identical en_short_say.wav source."
        ),
    }
    out = BENCH / "rvc_qwen_repeat_103.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print("Wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
