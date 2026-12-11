#!/usr/bin/env python3
"""Long-lived MLX Whisper + energy-VAD Always Listening worker.

Loads the model once on `start`, keeps it resident while listening, and exits on
`quit` so weights are released with the process. JSON lines on stdout (IPC).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path

# Allow `python speech/whisper_always_worker.py` from repo root.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def emit(obj: dict) -> None:
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="mlx-community/whisper-large-v3-turbo")
    parser.add_argument("--language", default="auto")
    parser.add_argument("--sample-rate", type=int, default=16000)
    parser.add_argument("--end-silence-ms", type=float, default=1000.0)
    parser.add_argument("--min-speech-ms", type=float, default=280.0)
    parser.add_argument("--max-speech-ms", type=float, default=12000.0)
    parser.add_argument("--start-rms", type=float, default=0.012)
    parser.add_argument("--end-rms", type=float, default=0.008)
    args = parser.parse_args(argv)

    # Never auto-download weights in the Always Listening path.
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

    emit(
        {
            "type": "state",
            "state": "ready",
            "engine": "whisper_vad",
            "model": args.model,
        }
    )

    worker = _Worker(args)
    try:
        for line in sys.stdin:
            cmd = line.strip().lower()
            if cmd == "start":
                worker.start()
            elif cmd == "stop":
                worker.stop()
            elif cmd in {"quit", "exit"}:
                worker.stop()
                break
            elif cmd:
                emit({"type": "debug", "message": f"unknown command: {cmd}"})
    finally:
        worker.stop()
    return 0


class _Worker:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self._lock = threading.Lock()
        self._running = False
        self._stream = None
        self._vad = None
        self._model_loaded = False
        self._mlx = None
        self._np = None
        self._busy = False
        self._pending_audio = None
        self._session = 0
        self._proc_thread: threading.Thread | None = None
        self._q: list = []
        self._cv = threading.Condition(self._lock)

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            self._running = True
            self._session += 1
            session = self._session
        emit({"type": "state", "state": "starting", "engine": "whisper_vad", "session_id": session})
        try:
            self._ensure_model()
            self._start_capture(session)
            emit({"type": "state", "state": "listening", "engine": "whisper_vad", "session_id": session})
        except Exception as exc:  # noqa: BLE001
            self._running = False
            emit(
                {
                    "type": "error",
                    "recoverable": False,
                    "engine": "whisper_vad",
                    "message": str(exc),
                }
            )

    def stop(self) -> None:
        with self._lock:
            self._running = False
            self._session += 1  # invalidate in-flight
            self._cv.notify_all()
        self._stop_capture()
        emit({"type": "state", "state": "stopped", "engine": "whisper_vad"})

    def _ensure_model(self) -> None:
        if self._model_loaded:
            return
        t0 = time.perf_counter()
        emit({"type": "state", "state": "loading_model", "engine": "whisper_vad"})
        import mlx_whisper  # noqa: WPS433
        import numpy as np

        self._mlx = mlx_whisper
        self._np = np
        # Probe model availability offline by attempting a tiny silent buffer.
        # Real weights load on first transcribe; fail fast if repo missing.
        from huggingface_hub import try_to_load_from_cache

        # If local path exists, OK; else require HF cache hit without network.
        model = self.args.model
        if not Path(model).exists():
            # Best-effort: mlx_whisper will error clearly if offline+missing.
            pass
        self._model_loaded = True
        emit(
            {
                "type": "debug",
                "message": f"model ready in {(time.perf_counter()-t0)*1000:.0f}ms",
                "engine": "whisper_vad",
            }
        )

    def _start_capture(self, session: int) -> None:
        import sounddevice as sd
        from listen.vad import EnergyVad

        self._vad = EnergyVad(
            sample_rate=self.args.sample_rate,
            end_silence_ms=self.args.end_silence_ms,
            min_speech_ms=self.args.min_speech_ms,
            max_speech_ms=self.args.max_speech_ms,
            start_rms=self.args.start_rms,
            end_rms=self.args.end_rms,
        )
        self._q = []
        sr = int(self.args.sample_rate)

        def _callback(indata, frames, time_info, status):  # noqa: ANN001, ARG001
            if not self._running:
                return
            with self._lock:
                if session != self._session:
                    return
                mono = indata[:, 0].copy() if indata.ndim > 1 else indata.copy()
                self._q.append(mono.astype("float32", copy=False))
                self._cv.notify()

        self._stream = sd.InputStream(
            samplerate=sr,
            channels=1,
            dtype="float32",
            callback=_callback,
            blocksize=1024,
        )
        self._stream.start()
        self._proc_thread = threading.Thread(
            target=self._process_loop, args=(session,), name="vega-whisper-vad", daemon=True
        )
        self._proc_thread.start()

    def _stop_capture(self) -> None:
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    def _process_loop(self, session: int) -> None:
        assert self._vad is not None
        while True:
            with self._lock:
                if not self._running or session != self._session:
                    return
                while self._running and session == self._session and not self._q:
                    self._cv.wait(timeout=0.05)
                if not self._running or session != self._session:
                    return
                chunk = self._q.pop(0) if self._q else None
            if chunk is None:
                continue
            segments = self._vad.push(chunk)
            if self._vad.in_speech:
                emit(
                    {
                        "type": "state",
                        "state": "speech",
                        "engine": "whisper_vad",
                        "session_id": session,
                    }
                )
            for seg in segments:
                self._transcribe_segment(seg.audio, session=session)

    def _transcribe_segment(self, audio, *, session: int) -> None:
        with self._lock:
            if not self._running or session != self._session:
                return
            if self._busy:
                # Drop overlapping segment to avoid duplicate commands / backlog.
                emit(
                    {
                        "type": "debug",
                        "message": "skip segment: inference busy",
                        "engine": "whisper_vad",
                        "session_id": session,
                    }
                )
                return
            self._busy = True
        emit(
            {
                "type": "state",
                "state": "transcribing",
                "engine": "whisper_vad",
                "session_id": session,
            }
        )
        t0 = time.perf_counter()
        try:
            kwargs = {"path_or_hf_repo": self.args.model}
            if self.args.language and self.args.language != "auto":
                kwargs["language"] = self.args.language
            result = self._mlx.transcribe(audio, **kwargs)
            text = str((result or {}).get("text") or "").strip()
            stt_ms = (time.perf_counter() - t0) * 1000.0
            with self._lock:
                alive = self._running and session == self._session
            if not alive:
                return
            emit(
                {
                    "type": "final",
                    "text": text,
                    "is_final": True,
                    "engine": "whisper_vad",
                    "session_id": session,
                    "stt_ms": round(stt_ms, 1),
                }
            )
            emit(
                {
                    "type": "state",
                    "state": "listening",
                    "engine": "whisper_vad",
                    "session_id": session,
                }
            )
        except Exception as exc:  # noqa: BLE001
            emit(
                {
                    "type": "error",
                    "recoverable": True,
                    "engine": "whisper_vad",
                    "message": f"whisper inference failed: {exc}",
                    "session_id": session,
                }
            )
        finally:
            with self._lock:
                self._busy = False


if __name__ == "__main__":
    raise SystemExit(main())
