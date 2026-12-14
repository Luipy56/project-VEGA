#!/usr/bin/env python3
"""Generate three English DOOM VEGA RVC tuning WAVs (identical source text).

A — approved baseline (index_rate 0.50, protect 0.50)
B — slightly less robotic (index_rate 0.70, protect 0.33)
C — conservative alternative (index_rate 0.40, protect 0.50, filter_radius 5)
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

LAB = Path.home() / "Library/Caches/vega-voice-lab"
OUT = LAB / "samples" / "tuning_103"
ROOT = Path(__file__).resolve().parents[1]
TEXT = (
    "I am VEGA. Running a local voice conversion check on Apple Silicon. "
    "Please listen for clarity and character."
)
VOICE = "Daniel"

PRESETS = {
    "A_baseline_approved": {
        "index_rate": 0.50,
        "protect": 0.50,
        "filter_radius": 3,
        "pitch": 0,
    },
    "B_less_robotic": {
        "index_rate": 0.70,
        "protect": 0.33,
        "filter_radius": 3,
        "pitch": 0,
    },
    "C_conservative": {
        "index_rate": 0.40,
        "protect": 0.50,
        "filter_radius": 5,
        "pitch": 0,
    },
}


def say_to_wav(out_wav: Path) -> None:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    aiff = out_wav.with_suffix(".aiff")
    subprocess.run(
        ["say", "-v", VOICE, "-o", str(aiff), TEXT],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["afconvert", "-f", "WAVE", "-d", "LEI16@48000", str(aiff), str(out_wav)],
        check=True,
        capture_output=True,
    )
    aiff.unlink(missing_ok=True)


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from context.tts_rvc import get_rvc_holder, reset_rvc_for_tests, rvc_config

    OUT.mkdir(parents=True, exist_ok=True)
    src = OUT / "en_medium_say_source.wav"
    say_to_wav(src)

    reset_rvc_for_tests()
    holder = get_rvc_holder()
    base = rvc_config({"tts_rvc": {"enabled": True}})
    # Warm once
    holder.ensure(base)

    meta: dict = {"text": TEXT, "voice": VOICE, "source": str(src), "presets": {}}
    for name, params in PRESETS.items():
        cfg = dict(base)
        cfg.update(params)
        dst = OUT / f"en_medium_rvc_{name}.wav"
        t0 = time.perf_counter()
        convert_s = holder.convert_file(cfg, inp=src, out=dst)
        wall = time.perf_counter() - t0
        meta["presets"][name] = {
            **params,
            "out": str(dst),
            "bytes": dst.stat().st_size if dst.is_file() else 0,
            "convert_s": round(convert_s, 3),
            "wall_s": round(wall, 3),
        }
        print(name, meta["presets"][name])

    meta_path = OUT / "TUNING.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("Wrote", meta_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
