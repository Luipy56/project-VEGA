"""Manage the Swift SFSpeechRecognizer helper subprocess."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from listen.logging_util import enforce_dir_budget, listener_text_log_path, log_event, rotate_file

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BIN = ROOT / "bin" / "VegaListener.app" / "Contents" / "MacOS" / "vega-listener"
FALLBACK_BIN = ROOT / "bin" / "vega-listener"


class AppleListenerProcess:
    def __init__(
        self,
        *,
        binary: Path | None = None,
        locale: str = "es_ES",
        silence_seconds: float = 1.0,
        max_utterance_seconds: float = 12.0,
        on_device: bool = True,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        env_bin = os.environ.get("VEGA_LISTENER_BIN")
        if binary is not None:
            self.binary = Path(binary)
        elif env_bin:
            self.binary = Path(env_bin)
        elif DEFAULT_BIN.is_file():
            self.binary = DEFAULT_BIN
        else:
            self.binary = FALLBACK_BIN
        self.locale = locale
        self.on_device = bool(on_device)
        self.silence_seconds = silence_seconds
        self.max_utterance_seconds = max_utterance_seconds
        self.on_event = on_event
        self._proc: subprocess.Popen[str] | None = None
        self._reader: threading.Thread | None = None
        self._err_reader: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return self.binary.is_file() and os.access(self.binary, os.X_OK)

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc and self._proc.poll() is None else None

    def start(self) -> None:
        with self._lock:
            if self._proc and self._proc.poll() is None:
                self._send("start")
                return
            if not self.available:
                raise FileNotFoundError(
                    f"vega-listener missing at {self.binary}. Build native/VegaListener."
                )
            log_path = listener_text_log_path()
            env = os.environ.copy()
            env["VEGA_LISTENER_LOG"] = str(log_path)
            self._proc = subprocess.Popen(
                [
                    str(self.binary),
                    "--locale",
                    self.locale,
                    "--silence",
                    str(self.silence_seconds),
                    "--max-utterance",
                    str(self.max_utterance_seconds),
                    "--on-device",
                    "true" if self.on_device else "false",
                    "--log-file",
                    str(log_path),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                env=env,
            )
            rotate_file(log_path)
            enforce_dir_budget()
            log_event(
                "listener_proc",
                "listener.process_started",
                file_name="vega.log",
                child_pid=self._proc.pid,
                locale=self.locale,
                on_device=self.on_device,
            )
            self._reader = threading.Thread(target=self._read_stdout, daemon=True, name="vega-listen-stdout")
            self._reader.start()
            self._err_reader = threading.Thread(target=self._read_stderr, daemon=True, name="vega-listen-stderr")
            self._err_reader.start()
            time.sleep(0.05)
            self._send("start")

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
        if not proc:
            return
        log_event("listener_proc", "listener.process_stop", child_pid=proc.pid)
        try:
            if proc.stdin:
                proc.stdin.write("stop\nquit\n")
                proc.stdin.flush()
        except Exception:
            pass
        try:
            proc.wait(timeout=1.5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def restart_recognition(self) -> bool:
        """One-shot recognition flush without killing the helper process.

        Sends soft ``stop`` then ``start`` so SFSpeechRecognizer begins a new
        session id. Used once at the end of a TTS speaking turn so delayed
        finals from the echo session cannot reach wake routing.
        """
        with self._lock:
            proc = self._proc
            if not proc or proc.poll() is not None or not proc.stdin:
                return False
            try:
                proc.stdin.write("stop\n")
                proc.stdin.flush()
            except Exception:
                return False
        time.sleep(0.05)
        with self._lock:
            proc = self._proc
            if not proc or proc.poll() is not None or not proc.stdin:
                return False
            try:
                proc.stdin.write("start\n")
                proc.stdin.flush()
            except Exception:
                return False
        log_event(
            "listener_proc",
            "listener.recognition_flushed",
            level="INFO",
            child_pid=proc.pid,
            reason="tts_turn_end",
        )
        return True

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
        """Stdout is IPC only (JSON events)."""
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
                log_event(
                    "listener_proc",
                    "listener.ipc_non_json",
                    level="DEBUG",
                    file_name="vega-listener.log",
                    line=line[:200],
                    rate_limit_s=2.0,
                )
                continue
            self._dispatch(event)

    def _read_stderr(self) -> None:
        """Stderr is diagnostics. Do not re-inject into on_event (avoids duplicate prefixes)."""
        proc = self._proc
        if not proc or not proc.stderr:
            return
        log_path = listener_text_log_path()
        lines = 0
        for line in proc.stderr:
            line = line.rstrip()
            if not line:
                continue
            lines += 1
            if lines % 50 == 0:
                rotate_file(log_path)
                enforce_dir_budget()
            # Prefer structured JSONL from helper; otherwise store as plain diagnostic.
            if line.startswith("{"):
                try:
                    obj = json.loads(line)
                    log_event(
                        "vega_listener",
                        str(obj.get("event") or "listener.stderr"),
                        level=str(obj.get("level") or "DEBUG"),
                        file_name="vega-listener.log",
                        **{k: v for k, v in obj.items() if k not in {"event", "level"}},
                    )
                    continue
                except json.JSONDecodeError:
                    pass
            log_event(
                "vega_listener",
                "listener.stderr",
                level="DEBUG",
                file_name="vega-listener.log",
                message=line[:500],
                rate_limit_s=0.2,
            )
