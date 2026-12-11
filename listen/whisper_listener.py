"""Subprocess controller for the MLX Whisper + VAD Always Listening worker."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from listen.logging_util import enforce_dir_budget, log_dir, log_event, rotate_file

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "speech" / "whisper_always_worker.py"


class WhisperAlwaysProcess:
    def __init__(
        self,
        *,
        model: str = "mlx-community/whisper-large-v3-turbo",
        language: str = "auto",
        end_silence_ms: float = 1000.0,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.model = model
        self.language = language
        self.end_silence_ms = end_silence_ms
        self.on_event = on_event
        self._proc: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        if not WORKER.is_file():
            return False
        try:
            import sounddevice  # noqa: F401
            import mlx_whisper  # noqa: F401
            return True
        except Exception:
            return False

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc and self._proc.poll() is None else None

    def start(self) -> None:
        with self._lock:
            if self._proc and self._proc.poll() is None:
                self._send("start")
                return
            if not self.available:
                raise RuntimeError(
                    "Whisper Always Listening unavailable. Install sounddevice + mlx-whisper "
                    "and run ./install-whisper.sh for model weights."
                )
            env = os.environ.copy()
            env.setdefault("HF_HUB_OFFLINE", "1")
            env.setdefault("TRANSFORMERS_OFFLINE", "1")
            log_path = log_dir() / "vega-whisper.log"
            rotate_file(log_path)
            enforce_dir_budget()
            self._proc = subprocess.Popen(
                [
                    sys.executable,
                    str(WORKER),
                    "--model",
                    self.model,
                    "--language",
                    self.language,
                    "--end-silence-ms",
                    str(self.end_silence_ms),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                cwd=str(ROOT),
                env=env,
            )
            log_event(
                "whisper_proc",
                "listener.process_started",
                child_pid=self._proc.pid,
                engine="whisper_vad",
                model=self.model,
            )
            threading.Thread(target=self._read_stdout, daemon=True, name="vega-whisper-out").start()
            threading.Thread(target=self._read_stderr, daemon=True, name="vega-whisper-err").start()
            time.sleep(0.05)
            self._send("start")

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
        if not proc:
            return
        log_event("whisper_proc", "listener.process_stop", child_pid=proc.pid, engine="whisper_vad")
        try:
            if proc.stdin:
                proc.stdin.write("stop\nquit\n")
                proc.stdin.flush()
        except Exception:
            pass
        try:
            proc.wait(timeout=3.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def shutdown(self) -> None:
        self.stop()

    def _send(self, cmd: str) -> None:
        if not self._proc or not self._proc.stdin:
            return
        self._proc.stdin.write(cmd + "\n")
        self._proc.stdin.flush()

    def _dispatch(self, event: dict[str, Any]) -> None:
        if not self.on_event:
            return
        try:
            self.on_event(event)
        except Exception:
            pass

    def _read_stdout(self) -> None:
        proc = self._proc
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            self._dispatch(event)

    def _read_stderr(self) -> None:
        proc = self._proc
        if not proc or not proc.stderr:
            return
        log_path = log_dir() / "vega-whisper.log"
        n = 0
        for line in proc.stderr:
            line = line.rstrip()
            if not line:
                continue
            n += 1
            if n % 40 == 0:
                rotate_file(log_path)
            log_event(
                "whisper_worker",
                "listener.stderr",
                level="DEBUG",
                file_name="vega-whisper.log",
                message=line[:500],
                rate_limit_s=0.25,
            )
