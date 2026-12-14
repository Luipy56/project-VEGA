#!/usr/bin/env python3
"""Runtime acceptance while integrate Aqua GUI is already running.

Does not launch a second UI. Exercises RVC audio path concurrently with the
live Aqua process and records responsiveness samples.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))

os.environ.setdefault("VEGA_TTS", "1")
os.environ.setdefault("VEGA_TTS_RVC", "1")

from context.tts_rvc import get_rvc_holder, make_tts_backend, rvc_config, reset_rvc_for_tests


def _pgrep_main() -> list[dict]:
    out = subprocess.check_output(["pgrep", "-lf", "python.*main.py"], text=True)
    rows = []
    for line in out.splitlines():
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        pid = int(parts[0])
        cwd = ""
        try:
            lsof = subprocess.check_output(
                ["lsof", "-a", "-p", str(pid), "-d", "cwd"], text=True
            )
            for ln in lsof.splitlines()[1:]:
                cwd = ln.split()[-1]
        except Exception:
            pass
        rows.append({"pid": pid, "cmd": parts[1], "cwd": cwd})
    return rows


def _sample_cpu(pid: int) -> float:
    try:
        out = subprocess.check_output(
            ["ps", "-p", str(pid), "-o", "pcpu="], text=True
        ).strip()
        return float(out or 0)
    except Exception:
        return -1.0


def _mem() -> dict:
    pagesize = int(subprocess.check_output(["pagesize"], text=True).strip())
    vals: dict[str, int] = {}
    for line in subprocess.check_output(["vm_stat"], text=True).splitlines():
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
        "wired_mb": mb("Pages wired down"),
        "compressor_mb": mb("Pages occupied by compressor"),
        "swap": swap,
    }


def main() -> int:
    report: dict = {"checks": {}, "pre_mem": _mem()}
    mains = [r for r in _pgrep_main() if "project-VEGA-wt-rvc-integrate" in r.get("cwd", "")]
    report["aqua_processes"] = mains
    if not mains:
        report["checks"]["aqua_running_integrate"] = "FAIL"
        print(json.dumps(report, indent=2))
        return 1
    report["checks"]["aqua_running_integrate"] = "PASS"
    gui_pid = mains[0]["pid"]
    report["gui_pid"] = gui_pid
    report["gui_cpu_before"] = _sample_cpu(gui_pid)

    cfg = {"tts_rvc": {"enabled": False}}  # env on
    rc = rvc_config(cfg)
    report["voice_a"] = {
        "index_rate": rc["index_rate"],
        "protect": rc["protect"],
        "filter_radius": rc["filter_radius"],
    }
    report["checks"]["voice_a"] = (
        "PASS"
        if rc["index_rate"] == 0.5 and rc["protect"] == 0.5 and rc["filter_radius"] == 3
        else "FAIL"
    )

    be = make_tts_backend(
        prompt_config=cfg,
        voice="Daniel",
        rate=None,
        voice_en="Daniel",
        voice_es="Mónica",
    )
    # EN RVC while GUI live
    t0 = time.perf_counter()
    ok_en = be.speak("VEGA online. Systems nominal.")
    ttfa = time.perf_counter() - t0  # includes synth+convert+play start-to-end
    report["en"] = {
        "ok": ok_en,
        "path": be.last_path,
        "wall_s": round(ttfa, 3),
        "convert_s": get_rvc_holder().last_convert_s,
        "load_s": get_rvc_holder().last_load_s,
    }
    report["gui_cpu_during_en"] = _sample_cpu(gui_pid)
    report["checks"]["en_rvc_with_gui"] = (
        "PASS" if ok_en and be.last_path == "rvc_en" else "FAIL"
    )

    ok_es = be.speak("Explica qué es un túnel SSH.")
    report["es"] = {"ok": ok_es, "path": be.last_path}
    report["checks"]["es_native_with_gui"] = (
        "PASS" if ok_es and be.last_path == "say_es" else "FAIL"
    )

    # GUI still alive after audio
    still = any(r["pid"] == gui_pid for r in _pgrep_main())
    report["checks"]["gui_alive_after_audio"] = "PASS" if still else "FAIL"
    report["gui_cpu_after"] = _sample_cpu(gui_pid)
    report["post_mem"] = _mem()

    fails = [k for k, v in report["checks"].items() if v == "FAIL"]
    report["result"] = "FAIL" if fails else "PASS"
    print(json.dumps(report, indent=2))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
