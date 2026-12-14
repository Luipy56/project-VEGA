#!/usr/bin/env python3
"""Warm MLX RVC worker (must run under rvc-mlx-realtime .venv Python).

Newline-delimited JSON on stdin/stdout. Keeps one RVCEngine resident.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any


def main() -> int:
    engine = None
    cfg_key = None
    index_path = ""

    def reply(obj: dict[str, Any]) -> None:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            reply({"ok": False, "error": f"bad_json: {exc}"})
            continue
        op = msg.get("op")
        try:
            if op == "ping":
                reply({"ok": True, "pid": __import__("os").getpid()})
            elif op == "shutdown":
                reply({"ok": True})
                return 0
            elif op == "ensure":
                key = (
                    msg["model_path"],
                    msg.get("index_path") or "",
                    msg.get("f0_method") or "rmvpe",
                    bool(msg.get("fp16", True)),
                )
                if engine is not None and cfg_key == key:
                    reply({"ok": True, "load_s": 0.0, "warm": True})
                    continue
                from rvc_mlx_rt.engine.rvc_engine import RVCEngine

                t0 = time.perf_counter()
                idx = msg.get("index_path") or ""
                if idx and not Path(idx).is_file():
                    idx = ""
                engine = RVCEngine.from_model(
                    model_path=str(msg["model_path"]),
                    index_path=idx,
                    f0_method=str(msg.get("f0_method") or "rmvpe"),
                    synth_fp16=bool(msg.get("fp16", True)),
                )
                index_path = getattr(engine, "index_path", "") or idx
                cfg_key = key
                reply({"ok": True, "load_s": time.perf_counter() - t0, "warm": False})
            elif op == "convert":
                if engine is None:
                    reply({"ok": False, "error": "engine_not_loaded"})
                    continue
                t0 = time.perf_counter()
                engine.convert_file(
                    in_path=str(msg["inp"]),
                    out_path=str(msg["out"]),
                    sid=0,
                    f0_up_key=int(msg.get("pitch", 0) or 0),
                    f0_method=str(msg.get("f0_method") or "rmvpe"),
                    index_path=index_path,
                    index_rate=float(msg.get("index_rate", 0.5) or 0.5),
                    protect=float(msg.get("protect", 0.5) or 0.5),
                    volume_envelope=1.0,
                    silence_gate=0.02,
                    filter_radius=int(msg.get("filter_radius", 3) or 3),
                    resample_sr=0,
                )
                reply({"ok": True, "convert_s": time.perf_counter() - t0})
            else:
                reply({"ok": False, "error": f"unknown_op:{op}"})
        except Exception as exc:  # noqa: BLE001
            reply({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
