#!/usr/bin/env python3
"""Reproducible RVC benches: Qwen unloaded / resident / generating.

Uses the cached Voice Lab model + MLX runtime. Does not enable production TTS.
Writes JSON under ~/Library/Caches/vega-voice-lab/bench/.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

LAB = Path.home() / "Library/Caches/vega-voice-lab"
BENCH = LAB / "bench"
SAMPLES = LAB / "samples"
ROOT = Path(__file__).resolve().parents[1]


def mem_snapshot() -> dict:
    out = subprocess.check_output(["vm_stat"], text=True)
    pagesize = int(subprocess.check_output(["pagesize"], text=True).strip())
    vals: dict[str, int] = {}
    for line in out.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        v = v.strip().rstrip(".")
        try:
            vals[k.strip()] = int(v)
        except ValueError:
            continue

    def mb(key: str) -> float | None:
        if key not in vals:
            return None
        return round(vals[key] * pagesize / 1024 / 1024, 1)

    swap = subprocess.check_output(["sysctl", "-n", "vm.swapusage"], text=True).strip()
    return {
        "free_mb": mb("Pages free"),
        "inactive_mb": mb("Pages inactive"),
        "wired_mb": mb("Pages wired down"),
        "compressor_pages_mb": mb("Pages occupied by compressor"),
        "swap": swap,
    }


def ollama(method: str, path: str, body: dict | None = None) -> dict:
    import urllib.request

    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:11434{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read().decode())


def ensure_sample() -> Path:
    src = SAMPLES / "en_short_say.wav"
    if src.is_file():
        return src
    SAMPLES.mkdir(parents=True, exist_ok=True)
    aiff = SAMPLES / "en_short_say.aiff"
    subprocess.run(
        [
            "say",
            "-v",
            "Daniel",
            "-o",
            str(aiff),
            "VEGA online. Systems nominal.",
        ],
        check=True,
    )
    subprocess.run(
        ["afconvert", "-f", "WAVE", "-d", "LEI16@48000", str(aiff), str(src)],
        check=True,
    )
    aiff.unlink(missing_ok=True)
    return src


def convert_once(holder, cfg, inp: Path, out: Path) -> float:
    return holder.convert_file(cfg, inp=inp, out=out)


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from context.tts_rvc import get_rvc_holder, reset_rvc_for_tests, rvc_config

    BENCH.mkdir(parents=True, exist_ok=True)
    src = ensure_sample()
    cfg = rvc_config({"tts_rvc": {"enabled": True}})
    report: dict = {
        "version": "0.0.103",
        "sample": str(src),
        "sample_bytes": src.stat().st_size,
        "pre_mem": mem_snapshot(),
        "scenarios": {},
    }

    # A — Qwen unloaded (best-effort stop), warm RVC alone
    try:
        ollama("POST", "/api/generate", {"model": "qwen3.5:9b", "keep_alive": 0, "prompt": ""})
    except Exception as exc:  # noqa: BLE001
        report["qwen_unload_note"] = f"{type(exc).__name__}: {exc}"
    time.sleep(1.0)
    reset_rvc_for_tests()
    holder = get_rvc_holder()
    out_a = BENCH / "bench_a_unloaded.wav"
    # cold-ish ensure + warm convert
    t_load0 = time.perf_counter()
    holder.ensure(cfg)
    load_a = time.perf_counter() - t_load0
    # discard first convert as warm-up if engine was cold
    convert_once(holder, cfg, src, out_a)
    t0 = time.perf_counter()
    infer_a = convert_once(holder, cfg, src, out_a)
    wall_a = time.perf_counter() - t0
    report["scenarios"]["A_qwen_unloaded"] = {
        "load_s": round(load_a, 3),
        "infer_s": round(infer_a, 3),
        "wall_s": round(wall_a, 3),
        "holder_load_s": holder.last_load_s,
        "mem": mem_snapshot(),
        "out": str(out_a),
    }

    # B — Qwen resident (prime with keep_alive)
    try:
        primed = ollama(
            "POST",
            "/api/generate",
            {
                "model": "qwen3.5:9b",
                "prompt": "Reply with OK only.",
                "stream": False,
                "keep_alive": "30m",
                "options": {"num_predict": 8},
            },
        )
        report["qwen_prime_eval_count"] = primed.get("eval_count")
        report["qwen_prime_eval_duration_ns"] = primed.get("eval_duration")
    except Exception as exc:  # noqa: BLE001
        report["qwen_prime_error"] = f"{type(exc).__name__}: {exc}"
    out_b = BENCH / "bench_b_resident.wav"
    infer_b = convert_once(holder, cfg, src, out_b)
    report["scenarios"]["B_qwen_resident"] = {
        "infer_s": round(infer_b, 3),
        "mem": mem_snapshot(),
        "out": str(out_b),
    }

    # C — Qwen actively generating concurrently with RVC
    out_c = BENCH / "bench_c_generating.wav"
    gen_result: dict = {}

    def run_generate() -> None:
        nonlocal gen_result
        try:
            gen_result = ollama(
                "POST",
                "/api/generate",
                {
                    "model": "qwen3.5:9b",
                    "prompt": (
                        "Write three short sentences about local voice synthesis "
                        "on Apple Silicon. No markdown."
                    ),
                    "stream": False,
                    "keep_alive": "30m",
                    "options": {"num_predict": 120},
                },
            )
        except Exception as exc:  # noqa: BLE001
            gen_result = {"error": f"{type(exc).__name__}: {exc}"}

    import threading

    th = threading.Thread(target=run_generate, daemon=True)
    th.start()
    time.sleep(0.15)  # overlap generation
    t_c0 = time.perf_counter()
    infer_c = convert_once(holder, cfg, src, out_c)
    wall_c = time.perf_counter() - t_c0
    th.join(timeout=180)
    eval_count = gen_result.get("eval_count") or 0
    eval_ns = gen_result.get("eval_duration") or 0
    tok_s = None
    if eval_count and eval_ns:
        tok_s = round(eval_count / (eval_ns / 1e9), 2)
    report["scenarios"]["C_qwen_generating"] = {
        "infer_s": round(infer_c, 3),
        "wall_s": round(wall_c, 3),
        "qwen_eval_count": eval_count,
        "qwen_eval_duration_ns": eval_ns,
        "qwen_tok_s": tok_s,
        "qwen_error": gen_result.get("error"),
        "mem": mem_snapshot(),
        "out": str(out_c),
    }

    # Baseline Qwen alone tok/s (after RVC idle)
    try:
        alone = ollama(
            "POST",
            "/api/generate",
            {
                "model": "qwen3.5:9b",
                "prompt": (
                    "Write three short sentences about local voice synthesis "
                    "on Apple Silicon. No markdown."
                ),
                "stream": False,
                "keep_alive": "10m",
                "options": {"num_predict": 120},
            },
        )
        ac = alone.get("eval_count") or 0
        ad = alone.get("eval_duration") or 0
        report["qwen_tok_s_alone"] = round(ac / (ad / 1e9), 2) if ac and ad else None
        report["qwen_alone_eval_count"] = ac
    except Exception as exc:  # noqa: BLE001
        report["qwen_alone_error"] = f"{type(exc).__name__}: {exc}"

    report["post_mem"] = mem_snapshot()
    out_json = BENCH / "rvc_qwen_bench_103.json"
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print("Wrote", out_json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
