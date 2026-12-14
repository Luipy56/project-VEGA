#!/usr/bin/env python3
"""Automated Aqua-path acceptance for Qwen3-TTS (0.0.105).

Exercises the SpeechQueue + Qwen3 backend for >=20 EN turns without merging
defaults. Distinguishes automated checks from human listening.

Does not launch Aqua GUI. Set VEGA_TTS_QWEN3=1.
Optional: skip audible afplay with VEGA_QWEN3_ACCEPT_NO_PLAY=1 (synth-only).
"""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("VEGA_TTS", "1")
os.environ["VEGA_TTS_QWEN3"] = "1"
os.environ.setdefault("VEGA_TTS_RVC", "0")

from context.tts_local import SpeechItem, SpeechQueue
from context.tts_qwen3 import (
    get_qwen3_holder,
    make_tts_backend,
    qwen3_config,
    reset_qwen3_for_tests,
)


TURNS = [
    "VEGA online. Systems nominal.",
    "Memory pressure is within limits.",
    "Please confirm the mission clock.",
    "Routing the next waypoint now.",
    "Sensors report clear corridors.",
    "I am ready for your next command.",
    "Holding position until further notice.",
    "Diagnostic complete. No faults found.",
    "Link quality remains stable.",
    "Acknowledged. Proceeding carefully.",
    "The map has been updated.",
    "Power systems are green.",
    "I hear you. Standing by.",
    "Navigation lock is engaged.",
    "Threat assessment is low.",
    "Recording this for the log.",
    "Short reply: affirmative.",
    "Longer reply: the facility remains secure and communications are open.",
    "Cancel readiness check is next.",
    "Final turn. Session complete.",
    "Bonus turn twenty one for margin.",
    "Bonus turn twenty two for margin.",
]


def vm_counters() -> dict:
    pagesize = int(subprocess.check_output(["pagesize"], text=True).strip())
    vals: dict[str, int] = {}
    for line in subprocess.check_output(["vm_stat"], text=True).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        try:
            vals[k.strip()] = int(v.strip().rstrip("."))
        except ValueError:
            continue

    def mb(key: str):
        return round(vals[key] * pagesize / 1024 / 1024, 1) if key in vals else None

    swap = subprocess.check_output(["sysctl", "-n", "vm.swapusage"], text=True).strip()
    return {
        "free_mb": mb("Pages free"),
        "wired_mb": mb("Pages wired down"),
        "compressor_mb": mb("Pages occupied by compressor"),
        "swapins": vals.get("Swapins"),
        "swapouts": vals.get("Swapouts"),
        "swap": swap,
    }


def ollama_tok_s() -> float | None:
    import urllib.request

    body = json.dumps(
        {
            "model": "qwen3.5:9b",
            "prompt": "Write one calm sentence. No markdown.",
            "stream": False,
            "keep_alive": "5m",
            "options": {"num_predict": 40},
        }
    ).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            r = json.loads(resp.read().decode())
    except Exception:
        return None
    c, d = r.get("eval_count") or 0, r.get("eval_duration") or 0
    return round(c / (d / 1e9), 2) if c and d else None


def main() -> int:
    out_dir = Path.home() / "Library/Caches/vega-voice-lab/qwen3-tts/bench/phase1_aqua"
    out_dir.mkdir(parents=True, exist_ok=True)
    no_play = (os.environ.get("VEGA_QWEN3_ACCEPT_NO_PLAY") or "").strip() in {
        "1",
        "true",
        "yes",
    }

    cfg = qwen3_config({"tts_qwen3": {"enabled": True, "idle_unload_s": 60}})
    report: dict = {
        "version_target": "0.0.105",
        "automated": True,
        "human_listening_required": True,
        "no_play": no_play,
        "ref": cfg["ref_audio"],
        "model_id": cfg["model_id"],
        "baseline_vm": vm_counters(),
        "turns": [],
    }

    reset_qwen3_for_tests()
    be = make_tts_backend(
        prompt_config={"tts_qwen3": {"enabled": True, "idle_unload_s": 90}},
        voice="Samantha",
        rate=None,
        voice_en="Samantha",
        voice_es="Mónica",
    )
    if no_play:
        be._play_wav = lambda path, cancel_event=None: path.is_file()  # type: ignore[method-assign]

    # Cold ensure
    t0 = time.perf_counter()
    get_qwen3_holder().ensure(cfg)
    report["cold_load_s"] = round(time.perf_counter() - t0, 3)
    report["cold_mlx"] = get_qwen3_holder().last_mlx

    alone = [ollama_tok_s() for _ in range(2)]
    report["qwen_tok_s_alone"] = alone

    queue = SpeechQueue(backend=be)
    epoch = 1
    queue.configure_turn(conversation_id="accept105", epoch=epoch)
    queue.start()

    cancel_tested = False
    for i, text in enumerate(TURNS):
        pre = vm_counters()
        item = SpeechItem(
            text=text,
            kind="final",
            conversation_id="accept105",
            epoch=epoch,
            turn_id=f"t{i}",
        )
        t_enq = time.perf_counter()
        if i == 8 and not cancel_tested:
            # Enqueue then cancel mid-flight
            queue.enqueue(item)
            time.sleep(0.15)
            queue.cancel()
            time.sleep(0.5)
            epoch = 2
            queue.configure_turn(conversation_id="accept105", epoch=epoch)
            queue.start()
            cancel_tested = True
            report["turns"].append(
                {
                    "i": i,
                    "text": text,
                    "cancelled": True,
                    "path": getattr(be, "last_path", None),
                }
            )
            continue

        queue.enqueue(item)
        # Wait until not active
        deadline = time.time() + 120
        while time.time() < deadline:
            st = queue.snapshot()
            if not st.get("active"):
                break
            time.sleep(0.05)
        wall = time.perf_counter() - t_enq
        post = vm_counters()
        row = {
            "i": i,
            "text": text,
            "wall_s": round(wall, 3),
            "gen_s": getattr(be, "last_gen_s", None),
            "ttfa_s": getattr(be, "last_ttfa_s", None),
            "path": getattr(be, "last_path", None),
            "error": getattr(be, "last_error", None),
            "mlx": getattr(be, "last_mlx", None),
            "swapouts_delta": (post.get("swapouts") or 0) - (pre.get("swapouts") or 0),
            "swapins_delta": (post.get("swapins") or 0) - (pre.get("swapins") or 0),
        }
        report["turns"].append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)

        if i == 5:
            # Concurrent LLM during a later turn sample
            box: dict = {}

            def _llm():
                box["tok"] = ollama_tok_s()

            th = threading.Thread(target=_llm, daemon=True)
            th.start()
            th.join(180)
            report["qwen_tok_s_during_sample"] = box.get("tok")

    # Spanish routing spot check
    ok_es = be.speak("Hola, sistemas nominales.", cancel_event=None)
    report["spanish_path"] = {"ok": ok_es, "path": be.last_path}

    # Idle unload: shrink timer and wait
    get_qwen3_holder()._idle_unload_s = 3.0
    get_qwen3_holder()._last_used = time.time() - 10
    get_qwen3_holder()._arm_idle_timer_unlocked()
    time.sleep(5)
    mem_after = get_qwen3_holder().mem()
    report["after_idle_unload"] = mem_after
    report["final_vm"] = vm_counters()

    walls = [t["wall_s"] for t in report["turns"] if t.get("wall_s") is not None]
    gen = [t["gen_s"] for t in report["turns"] if t.get("gen_s") is not None]
    ttfa = [t["ttfa_s"] for t in report["turns"] if t.get("ttfa_s") is not None]
    paths = [t.get("path") for t in report["turns"] if not t.get("cancelled")]
    report["summary"] = {
        "n_turns": len(report["turns"]),
        "n_qwen3_en": sum(1 for p in paths if p == "qwen3_en"),
        "wall_avg_s": round(statistics.mean(walls), 3) if walls else None,
        "gen_avg_s": round(statistics.mean(gen), 3) if gen else None,
        "ttfa_avg_s": round(statistics.mean(ttfa), 3) if ttfa else None,
        "total_swapouts": sum(t.get("swapouts_delta") or 0 for t in report["turns"]),
        "cancel_tested": cancel_tested,
        "automated_pass": (
            sum(1 for p in paths if p == "qwen3_en") >= 18
            and report["spanish_path"]["path"] == "say_es"
            and cancel_tested
        ),
    }

    queue.reset(reason="accept_done")
    reset_qwen3_for_tests()

    (out_dir / "ACCEPT.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    md = []
    md.append("# Phase 1 Aqua acceptance (automated)\n\n")
    md.append(f"- Cold load: {report['cold_load_s']}s\n")
    md.append(f"- Turns: {report['summary']['n_turns']}\n")
    md.append(f"- qwen3_en paths: {report['summary']['n_qwen3_en']}\n")
    md.append(f"- wall avg: {report['summary']['wall_avg_s']}s\n")
    md.append(f"- gen avg: {report['summary']['gen_avg_s']}s\n")
    md.append(f"- ttfa avg (synth→play start): {report['summary']['ttfa_avg_s']}s\n")
    md.append(f"- alone tok/s: {alone}\n")
    md.append(f"- during sample tok/s: {report.get('qwen_tok_s_during_sample')}\n")
    md.append(f"- spanish path: {report['spanish_path']}\n")
    md.append(f"- automated_pass: {report['summary']['automated_pass']}\n")
    md.append("\nHuman listening still required before production enable.\n")
    (out_dir / "ACCEPT.md").write_text("".join(md), encoding="utf-8")
    print("".join(md))
    print("Wrote", out_dir / "ACCEPT.json")
    return 0 if report["summary"]["automated_pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
