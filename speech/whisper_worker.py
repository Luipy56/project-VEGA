#!/usr/bin/env python3
"""Short-lived MLX Whisper subprocess.

Invoked only for transcription. Loads the model, prints one JSON line to stdout,
then exits so GPU/CPU model memory is released with the process.

Never import this module from the VEGA UI process for transcription — spawn it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path


def _fail(message: str, *, code: int = 1) -> int:
    print(json.dumps({"ok": False, "error": message, "text": "", "stt_ms": 0.0}), flush=True)
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="VEGA isolated MLX Whisper worker")
    parser.add_argument("--audio", type=Path, required=True, help="WAV/NPY audio path")
    parser.add_argument(
        "--model",
        default="mlx-community/whisper-large-v3-turbo",
        help="Local path or HF repo id (must already be cached unless --allow-download)",
    )
    parser.add_argument("--language", default="auto", help="auto | en | es | …")
    parser.add_argument(
        "--allow-download",
        action="store_true",
        help="Permit Hugging Face downloads (install/setup only)",
    )
    args = parser.parse_args(argv)

    if not args.audio.is_file():
        return _fail(f"Audio file missing: {args.audio}")

    if not args.allow_download:
        # Refuse silent model pulls — install-whisper.sh must fetch weights explicitly.
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

    t_import = time.perf_counter()
    try:
        import mlx_whisper  # noqa: WPS433 — intentional worker-only import
        import numpy as np
    except Exception as exc:  # noqa: BLE001
        return _fail(f"mlx-whisper unavailable: {exc}")
    import_ms = (time.perf_counter() - t_import) * 1000

    # Load audio
    try:
        suffix = args.audio.suffix.lower()
        if suffix == ".npy":
            audio = np.load(str(args.audio))
        else:
            # Prefer soundfile/wav via mlx_whisper path handling: pass file path through.
            audio = str(args.audio)
    except Exception as exc:  # noqa: BLE001
        return _fail(f"Failed to load audio: {exc}")

    kwargs: dict = {"path_or_hf_repo": args.model}
    if args.language and args.language != "auto":
        kwargs["language"] = args.language

    t0 = time.perf_counter()
    try:
        result = mlx_whisper.transcribe(audio, **kwargs)
    except Exception as exc:  # noqa: BLE001
        err = str(exc)
        if "offline" in err.lower() or "is not a local folder" in err.lower() or "not found" in err.lower():
            return _fail(
                "Whisper model not available offline. Run ./install-whisper.sh to download "
                f"weights for {args.model}. ({err})"
            )
        return _fail(f"Transcription failed: {err}")
    stt_ms = (time.perf_counter() - t0) * 1000

    text = ""
    if isinstance(result, dict):
        text = str(result.get("text") or "").strip()
    else:
        text = str(result).strip()

    print(
        json.dumps(
            {
                "ok": True,
                "text": text,
                "stt_ms": round(stt_ms, 1),
                "import_ms": round(import_ms, 1),
                "model": args.model,
                "language": args.language,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
