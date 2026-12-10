"""Speech mode manager — Dictation default; Whisper via isolated subprocess."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]

MODE_DICTATION = "macos_dictation"
MODE_WHISPER = "mlx_whisper"


def speech_deps_status() -> dict[str, Any]:
    """Filesystem-only availability check — does not import mlx_whisper."""
    sounddevice_ok = False
    mlx_ok = False
    sounddevice_hint = "missing"
    mlx_hint = "missing"
    for entry in sys.path:
        base = Path(entry)
        if not sounddevice_ok and (base / "sounddevice.py").is_file():
            sounddevice_ok = True
            sounddevice_hint = "installed"
        if not mlx_ok and (base / "mlx_whisper").is_dir():
            mlx_ok = True
            mlx_hint = "installed"
        if sounddevice_ok and mlx_ok:
            break
    return {
        "sounddevice": sounddevice_ok,
        "mlx_whisper": mlx_ok,
        "ready": sounddevice_ok and mlx_ok,
        "sounddevice_hint": sounddevice_hint,
        "mlx_whisper_hint": mlx_hint,
        "install_hint": "./install-whisper.sh",
    }


def _write_wav_f32_mono(path: Path, audio: Any, sample_rate: int) -> None:
    """Write float32 mono PCM as 16-bit WAV without requiring soundfile."""
    import wave

    import numpy as np

    clipped = np.clip(np.asarray(audio, dtype=np.float32), -1.0, 1.0)
    pcm = (clipped * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm.tobytes())


@dataclass
class SpeechSnapshot:
    mode: str
    phase: str  # idle | recording | loading_whisper | transcribing | ready | error
    level: float = 0.0
    rms: float = 0.0
    elapsed: float = 0.0
    message: str = ""
    worker_pid: int | None = None
    whisper_ready: bool = False
    last_text: str = ""
    last_stt_ms: float | None = None
    mic: dict[str, Any] | None = None


class SpeechManager:
    """Owns mic capture in-process and Whisper transcription out-of-process."""

    def __init__(
        self,
        *,
        mode: str = MODE_DICTATION,
        model: str = "mlx-community/whisper-large-v3-turbo",
        language: str = "auto",
        max_seconds: float = 15.0,
        timeout_seconds: float = 180.0,
        sample_rate: int = 16000,
        config_path: Path | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.mode = mode if mode in {MODE_DICTATION, MODE_WHISPER} else MODE_DICTATION
        self.model = model
        self.language = language
        self.max_seconds = max_seconds
        self.timeout_seconds = timeout_seconds
        self.sample_rate = sample_rate
        self.config_path = config_path or (ROOT / "config.toml")
        self.on_event = on_event

        self._lock = threading.Lock()
        self._recorder = None
        self._phase = "idle"
        self._message = ""
        self._last_text = ""
        self._last_stt_ms: float | None = None
        self._worker: subprocess.Popen[str] | None = None
        self._worker_pid: int | None = None
        self._temp_files: list[Path] = []
        self._cancel = threading.Event()

    # —— mode ——
    def set_mode(self, mode: str) -> dict[str, Any]:
        mode = MODE_WHISPER if mode == MODE_WHISPER else MODE_DICTATION
        with self._lock:
            if mode == self.mode:
                return self.snapshot().__dict__
            # Switching modes must never load Whisper; cancel any active work.
            self._cancel_locked(reason="Mode changed")
            self.mode = mode
            self._phase = "idle"
            self._message = ""
        self._persist_mode(mode)
        self._emit({"type": "mode", "mode": mode})
        return self.snapshot().__dict__

    def _persist_mode(self, mode: str) -> None:
        path = self.config_path
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return
        lines = text.splitlines(keepends=True)
        out: list[str] = []
        in_speech = False
        replaced = False
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                in_speech = stripped == "[speech]"
            if in_speech and stripped.startswith("input_mode"):
                indent = line[: len(line) - len(line.lstrip())]
                out.append(f'{indent}input_mode = "{mode}"\n')
                replaced = True
                continue
            out.append(line)
        if not replaced:
            if not text.endswith("\n"):
                out.append("\n")
            out.append("\n[speech]\n")
            out.append(f'input_mode = "{mode}"\n')
        try:
            path.write_text("".join(out), encoding="utf-8")
        except OSError:
            pass

    # —— status ——
    def snapshot(self) -> SpeechSnapshot:
        deps = speech_deps_status()
        level = 0.0
        rms = 0.0
        elapsed = 0.0
        mic = None
        with self._lock:
            rec = self._recorder
            phase = self._phase
            message = self._message
            mode = self.mode
            worker_pid = self._worker_pid
            last_text = self._last_text
            last_stt_ms = self._last_stt_ms
        if rec is not None:
            level = float(rec.level)
            rms = float(rec.rms)
            elapsed = float(rec.elapsed)
            mic = rec.diagnostics.as_dict()
        return SpeechSnapshot(
            mode=mode,
            phase=phase,
            level=level,
            rms=rms,
            elapsed=elapsed,
            message=message,
            worker_pid=worker_pid,
            whisper_ready=bool(deps["ready"]),
            last_text=last_text,
            last_stt_ms=last_stt_ms,
            mic=mic,
        )

    def worker_running(self) -> bool:
        with self._lock:
            proc = self._worker
            if proc is None:
                return False
            return proc.poll() is None

    # —— recording / transcription ——
    def toggle_record(self) -> dict[str, Any]:
        if self.mode != MODE_WHISPER:
            return {"ok": False, "error": "Switch to MLX Whisper mode to record."}
        with self._lock:
            recording = self._recorder is not None and self._recorder.recording
        if recording:
            return self.stop_and_transcribe()
        return self.start_recording()

    def start_recording(self) -> dict[str, Any]:
        if self.mode != MODE_WHISPER:
            return {"ok": False, "error": "Whisper mode required"}
        deps = speech_deps_status()
        if not deps["sounddevice"]:
            return {
                "ok": False,
                "error": "sounddevice not installed. Run ./install-whisper.sh",
                "phase": "error",
            }
        with self._lock:
            if self._worker is not None and self._worker.poll() is None:
                return {"ok": False, "error": "Transcription still running", "phase": self._phase}
            if self._recorder is not None and self._recorder.recording:
                return {"ok": False, "error": "Already recording", "phase": "recording"}
            self._cancel.clear()
            try:
                from speech.capture import MicRecorder

                rec = MicRecorder(
                    target_sample_rate=self.sample_rate,
                    max_seconds=self.max_seconds,
                )
                rec.start()
                self._recorder = rec
                self._phase = "recording"
                self._message = "Recording…"
            except Exception as exc:  # noqa: BLE001
                self._phase = "error"
                self._message = str(exc)
                self._recorder = None
                return {"ok": False, "error": str(exc), "phase": "error"}
        self._emit({"type": "phase", "phase": "recording"})
        return {"ok": True, **self.snapshot().__dict__}

    def stop_and_transcribe(self) -> dict[str, Any]:
        with self._lock:
            rec = self._recorder
            self._recorder = None
        if rec is None:
            return {"ok": False, "error": "Not recording", "phase": self._phase}

        try:
            audio = rec.stop()
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._phase = "error"
                self._message = str(exc)
            return {"ok": False, "error": str(exc), "phase": "error"}

        if self._cancel.is_set():
            with self._lock:
                self._phase = "idle"
                self._message = "Cancelled"
            return {"ok": False, "cancelled": True, "phase": "idle"}

        if audio is None or getattr(audio, "size", 0) == 0:
            diag = rec.silence_diagnosis()
            with self._lock:
                self._phase = "error"
                self._message = f"Silent or empty recording. {diag}"
            return {"ok": False, "error": self._message, "phase": "error", "mic": rec.diagnostics.as_dict()}

        deps = speech_deps_status()
        if not deps["mlx_whisper"]:
            with self._lock:
                self._phase = "error"
                self._message = "mlx-whisper not installed. Run ./install-whisper.sh"
            return {"ok": False, "error": self._message, "phase": "error"}

        # Persist audio for the worker, then spawn — model loads only here.
        try:
            fd, tmp_name = tempfile.mkstemp(prefix="vega-whisper-", suffix=".wav")
            os.close(fd)
            tmp = Path(tmp_name)
            _write_wav_f32_mono(tmp, audio, self.sample_rate)
            self._temp_files.append(tmp)
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._phase = "error"
                self._message = f"Failed to write audio: {exc}"
            return {"ok": False, "error": self._message, "phase": "error"}

        with self._lock:
            self._phase = "loading_whisper"
            self._message = "Loading Whisper…"
        self._emit({"type": "phase", "phase": "loading_whisper"})

        result = self._run_worker(tmp)

        with self._lock:
            if result.get("cancelled"):
                self._phase = "idle"
                self._message = "Cancelled"
            elif result.get("ok"):
                self._phase = "ready"
                self._last_text = str(result.get("text") or "")
                self._last_stt_ms = result.get("stt_ms")
                self._message = "Transcription ready — edit or Run"
            else:
                self._phase = "error"
                self._message = str(result.get("error") or "Transcription failed")
        self._emit({"type": "phase", "phase": self._phase, "result": result})
        self._cleanup_temps()
        return {**result, **self.snapshot().__dict__}

    def _run_worker(self, audio_path: Path) -> dict[str, Any]:
        cmd = [
            sys.executable,
            "-m",
            "speech.whisper_worker",
            "--audio",
            str(audio_path),
            "--model",
            self.model,
            "--language",
            self.language,
        ]
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        # Ensure no HF download in the default worker path.
        env.setdefault("HF_HUB_OFFLINE", "1")
        env.setdefault("TRANSFORMERS_OFFLINE", "1")

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
                start_new_session=True,  # own process group for clean kill
            )
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"Failed to start Whisper worker: {exc}"}

        with self._lock:
            self._worker = proc
            self._worker_pid = proc.pid
            self._phase = "transcribing"
            self._message = "Transcribing…"
        self._emit({"type": "phase", "phase": "transcribing", "worker_pid": proc.pid})

        deadline = time.monotonic() + float(self.timeout_seconds)
        stdout = ""
        stderr = ""
        try:
            while True:
                if self._cancel.is_set():
                    self._kill_worker(proc)
                    return {"ok": False, "cancelled": True, "error": "Cancelled"}
                if time.monotonic() > deadline:
                    self._kill_worker(proc)
                    return {"ok": False, "error": f"Whisper timed out after {self.timeout_seconds:.0f}s"}
                rc = proc.poll()
                if rc is not None:
                    stdout, stderr = proc.communicate(timeout=2)
                    break
                time.sleep(0.05)
        finally:
            with self._lock:
                if self._worker is proc:
                    self._worker = None
                    self._worker_pid = None

        line = ""
        for raw in (stdout or "").splitlines():
            raw = raw.strip()
            if raw.startswith("{"):
                line = raw
        if not line:
            err = (stderr or "").strip() or "Whisper worker produced no JSON"
            return {"ok": False, "error": err[:500], "stderr": (stderr or "")[:500]}
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            return {"ok": False, "error": f"Invalid worker JSON: {line[:200]}"}
        if not payload.get("ok"):
            return {"ok": False, "error": payload.get("error") or "Transcription failed"}
        return {
            "ok": True,
            "text": payload.get("text") or "",
            "stt_ms": payload.get("stt_ms"),
            "import_ms": payload.get("import_ms"),
            "model": payload.get("model"),
        }

    def cancel(self) -> dict[str, Any]:
        with self._lock:
            self._cancel_locked(reason="Cancelled")
        self._cleanup_temps()
        self._emit({"type": "phase", "phase": "idle"})
        return {"ok": True, **self.snapshot().__dict__}

    def _cancel_locked(self, *, reason: str) -> None:
        self._cancel.set()
        rec = self._recorder
        self._recorder = None
        if rec is not None:
            try:
                rec.cancel()
            except Exception:  # noqa: BLE001
                pass
        proc = self._worker
        if proc is not None:
            self._kill_worker(proc)
            self._worker = None
            self._worker_pid = None
        self._phase = "idle"
        self._message = reason

    def shutdown(self) -> None:
        with self._lock:
            self._cancel_locked(reason="Shutdown")
        self._cleanup_temps()

    def _kill_worker(self, proc: subprocess.Popen[str]) -> None:
        try:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
        except Exception:  # noqa: BLE001
            try:
                proc.terminate()
            except Exception:  # noqa: BLE001
                pass
        try:
            proc.wait(timeout=2)
        except Exception:  # noqa: BLE001
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
            try:
                proc.wait(timeout=1)
            except Exception:  # noqa: BLE001
                pass

    def _cleanup_temps(self) -> None:
        for path in list(self._temp_files):
            try:
                path.unlink(missing_ok=True)
            except Exception:  # noqa: BLE001
                pass
        self._temp_files.clear()

    def _emit(self, event: dict[str, Any]) -> None:
        if self.on_event is None:
            return
        try:
            self.on_event(event)
        except Exception:  # noqa: BLE001
            pass
