#!/usr/bin/env python3
"""Isolated VEGA Voice Lab runner (offline say -> RVC MLX -> WAV).

Does not import Project VEGA production modules. Expects the isolated
toolchain at ~/Library/Caches/vega-voice-lab/rvc-mlx-realtime.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

LAB = Path.home() / "Library/Caches/vega-voice-lab"
RVC_ROOT = LAB / "rvc-mlx-realtime"
MODEL_PTH = LAB / "models/Vega_unpacked/Vega.pth"
MODEL_INDEX = LAB / "models/Vega_unpacked/added_IVF694_Flat_nprobe_1_Vega_v2.index"
SAMPLES = LAB / "samples"
BENCH = LAB / "bench"

DEFAULT_VOICES = {
    "en": "Daniel",
    "es": "Reed (Spanish (Spain))",
}


def _uv_run(args: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    uv = Path.home() / ".local/bin/uv"
    cmd = [str(uv) if uv.is_file() else "uv", "run", *args]
    return subprocess.run(
        cmd,
        cwd=str(RVC_ROOT),
        env=env or os.environ.copy(),
        text=True,
        capture_output=True,
        check=False,
    )


def say_to_wav(*, text: str, voice: str, out_wav: Path) -> float:
    """Synthesize with macOS say into AIFF then convert to WAV via afconvert."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    aiff = out_wav.with_suffix(".aiff")
    t0 = time.perf_counter()
    subprocess.run(
        ["say", "-v", voice, "-o", str(aiff), text],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "afconvert",
            "-f",
            "WAVE",
            "-d",
            "LEI16@48000",
            str(aiff),
            str(out_wav),
        ],
        check=True,
        capture_output=True,
    )
    aiff.unlink(missing_ok=True)
    return time.perf_counter() - t0


def convert_rvc(*, inp: Path, out: Path, pitch: int = 0) -> tuple[float, str]:
    t0 = time.perf_counter()
    proc = _uv_run(
        [
            "rvc-mlx",
            "convert",
            "--model",
            str(MODEL_PTH),
            "--index",
            str(MODEL_INDEX),
            "--input",
            str(inp),
            "--output",
            str(out),
            "--pitch",
            str(pitch),
            "--f0-method",
            "rmvpe",
            "--fp16",
        ]
    )
    dt = time.perf_counter() - t0
    log = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0:
        raise RuntimeError(f"rvc-mlx failed ({proc.returncode}):\n{log[-4000:]}")
    return dt, log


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


def main() -> int:
    ap = argparse.ArgumentParser(description="VEGA Voice Lab offline pipeline")
    ap.add_argument("--lang", choices=["en", "es", "both"], default="both")
    ap.add_argument("--pitch", type=int, default=0)
    ap.add_argument("--skip-rvc", action="store_true", help="only generate say WAVs")
    args = ap.parse_args()

    SAMPLES.mkdir(parents=True, exist_ok=True)
    BENCH.mkdir(parents=True, exist_ok=True)

    texts = {
        "en": {
            "short": "VEGA online. Systems nominal.",
            "medium": (
                "I am VEGA. Running a local voice conversion check on Apple Silicon. "
                "Please listen for clarity and character."
            ),
            "long": (
                "Mission update. Local inference is active. Memory pressure is under review. "
                "This longer sample exercises sentence boundaries, consonants, and sustained "
                "spoken dialogue after RVC conversion. End of sample."
            ),
        },
        "es": {
            "short": "VEGA en línea. Sistemas nominales.",
            "medium": (
                "Soy VEGA. Esta es una prueba local de conversión de voz en Apple Silicon. "
                "Escucha la claridad y el carácter de la voz."
            ),
            "long": (
                "Informe de misión. La inferencia local está activa. Revisamos la presión de "
                "memoria. Esta muestra larga prueba fronteras de frase, consonantes y diálogo "
                "hablado tras la conversión RVC. Fin de la muestra."
            ),
        },
    }

    langs = ["en", "es"] if args.lang == "both" else [args.lang]
    report: dict = {
        "pre_mem": mem_snapshot(),
        "model_pth": str(MODEL_PTH),
        "model_index": str(MODEL_INDEX),
        "runs": [],
    }

    if not MODEL_PTH.is_file():
        print("Missing model:", MODEL_PTH, file=sys.stderr)
        return 2

    for lang in langs:
        voice = DEFAULT_VOICES[lang]
        for length, text in texts[lang].items():
            stem = f"{lang}_{length}"
            src = SAMPLES / f"{stem}_say.wav"
            dst = SAMPLES / f"{stem}_rvc.wav"
            row: dict = {"lang": lang, "length": length, "voice": voice, "chars": len(text)}
            try:
                row["say_s"] = round(say_to_wav(text=text, voice=voice, out_wav=src), 3)
                row["src_wav"] = str(src)
                row["src_bytes"] = src.stat().st_size
                if not args.skip_rvc:
                    conv_s, log = convert_rvc(inp=src, out=dst, pitch=args.pitch)
                    row["rvc_wall_s"] = round(conv_s, 3)
                    row["dst_wav"] = str(dst)
                    row["dst_bytes"] = dst.stat().st_size
                    # Parse RTF line if present
                    for line in log.splitlines():
                        if "RTF" in line or "Models ready" in line or "audio" in line:
                            row.setdefault("rvc_log_lines", []).append(line.strip())
                print(json.dumps(row, ensure_ascii=False))
            except Exception as exc:  # noqa: BLE001
                row["error"] = f"{type(exc).__name__}: {exc}"
                print(json.dumps(row, ensure_ascii=False), file=sys.stderr)
            report["runs"].append(row)

    report["post_mem"] = mem_snapshot()
    out_json = BENCH / "voice_lab_runs.json"
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Wrote", out_json)
    return 0 if all("error" not in r for r in report["runs"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
