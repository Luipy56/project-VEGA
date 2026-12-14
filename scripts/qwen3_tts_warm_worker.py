#!/usr/bin/env python3
"""Warm Qwen3-TTS worker (must run under vega-voice-lab qwen3-tts .venv).

Newline-delimited JSON on stdin/stdout. Keeps one MLX TTS model resident.
Ops: ping | ensure | synthesize | unload | mem | shutdown
"""

from __future__ import annotations

import gc
import json
import os
import sys
import time
from pathlib import Path
from typing import Any


def _mlx_mem() -> dict[str, float]:
    try:
        import mlx.core as mx

        return {
            "active_mb": round(mx.get_active_memory() / 1024 / 1024, 2),
            "peak_mb": round(mx.get_peak_memory() / 1024 / 1024, 2),
            "cache_mb": round(mx.get_cache_memory() / 1024 / 1024, 2),
        }
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"}  # type: ignore[return-value]


def _write_wav(audio, path: Path, sr: int) -> float:
    import numpy as np
    import soundfile as sf

    if hasattr(audio, "tolist"):
        arr = np.array(audio.tolist(), dtype=np.float32)
    else:
        arr = np.asarray(audio, dtype=np.float32)
    if arr.ndim > 1:
        arr = arr.reshape(-1)
    peak = float(np.max(np.abs(arr))) if arr.size else 0.0
    if peak > 1.0:
        arr = arr / peak
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), arr, int(sr))
    return float(len(arr) / sr) if sr else 0.0


def main() -> int:
    import warnings
    from contextlib import redirect_stdout

    warnings.filterwarnings("ignore")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
    # Mirror accidental prints to stderr so stdout stays NDJSON.
    class _StdoutGuard:
        def write(self, s):
            if s and s.strip():
                sys.stderr.write(s)
                if not s.endswith("\n"):
                    sys.stderr.write("\n")
            return len(s or "")
        def flush(self):
            sys.stderr.flush()

    _real_stdout = sys.stdout
    model = None
    model_id: str | None = None
    loaded_at: float | None = None

    def reply(obj: dict[str, Any]) -> None:
        _real_stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        _real_stdout.flush()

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
                reply({"ok": True, "pid": os.getpid(), "warm": model is not None})
            elif op == "mem":
                reply({"ok": True, "mlx": _mlx_mem(), "warm": model is not None})
            elif op == "shutdown":
                model = None
                gc.collect()
                try:
                    import mlx.core as mx

                    mx.clear_cache()
                except Exception:
                    pass
                reply({"ok": True})
                return 0
            elif op == "unload":
                model = None
                model_id = None
                loaded_at = None
                gc.collect()
                try:
                    import mlx.core as mx

                    mx.clear_cache()
                    mx.reset_peak_memory()
                except Exception:
                    pass
                reply({"ok": True, "mlx": _mlx_mem()})
            elif op == "ensure":
                mid = str(msg.get("model_id") or "").strip()
                if not mid:
                    reply({"ok": False, "error": "missing_model_id"})
                    continue
                if model is not None and model_id == mid:
                    reply(
                        {
                            "ok": True,
                            "load_s": 0.0,
                            "warm": True,
                            "mlx": _mlx_mem(),
                        }
                    )
                    continue
                from mlx_audio.tts.utils import load_model
                import mlx.core as mx

                mx.reset_peak_memory()
                t0 = time.perf_counter()
                sys.stdout = _StdoutGuard()
                try:
                    model = load_model(mid)
                finally:
                    sys.stdout = _real_stdout
                model_id = mid
                loaded_at = time.time()
                reply(
                    {
                        "ok": True,
                        "load_s": round(time.perf_counter() - t0, 3),
                        "warm": False,
                        "mlx": _mlx_mem(),
                        "loaded_at": loaded_at,
                    }
                )
            elif op == "synthesize":
                if model is None:
                    reply({"ok": False, "error": "model_not_loaded"})
                    continue
                text = str(msg.get("text") or "").strip()
                ref_audio = str(msg.get("ref_audio") or "")
                ref_text = str(msg.get("ref_text") or "")
                out_path = Path(str(msg.get("out") or ""))
                if not text or not ref_audio or not out_path:
                    reply({"ok": False, "error": "missing_text_ref_or_out"})
                    continue
                if not Path(ref_audio).is_file():
                    reply({"ok": False, "error": f"ref_missing:{ref_audio}"})
                    continue
                import mlx.core as mx
                import numpy as np

                mx.reset_peak_memory()
                t0 = time.perf_counter()
                sys.stdout = _StdoutGuard()
                try:
                        results = list(
                        model.generate(
                            text=text,
                            ref_audio=ref_audio,
                            ref_text=ref_text,
                            language=str(msg.get("language") or "auto"),
                            temperature=float(msg.get("temperature", 0.3) or 0.3),
                            repetition_penalty=float(
                                msg.get("repetition_penalty", 1.3) or 1.3
                            ),
                            verbose=False,
                        )
                    )
                finally:
                    sys.stdout = _real_stdout
                parts = []
                sr = 24000
                for r in results:
                    parts.append(
                        np.array(r.audio.tolist(), dtype=np.float32).reshape(-1)
                    )
                    sr = int(getattr(r, "sample_rate", None) or sr)
                audio = (
                    np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)
                )
                audio_s = _write_wav(audio, out_path, sr)
                gen_s = time.perf_counter() - t0
                reply(
                    {
                        "ok": True,
                        "gen_s": round(gen_s, 3),
                        "audio_s": round(audio_s, 3),
                        "rtf": round(gen_s / audio_s, 3) if audio_s > 0 else None,
                        "segments": len(results),
                        "out": str(out_path),
                        "mlx": _mlx_mem(),
                    }
                )
            else:
                reply({"ok": False, "error": f"unknown_op:{op}"})
        except Exception as exc:  # noqa: BLE001
            reply({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
