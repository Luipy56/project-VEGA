"""Microphone capture (Phase 1A patterns). No mlx_whisper imports."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np


@dataclass
class MicDiagnostics:
    device_index: int | None = None
    device_name: str = "—"
    host_api: str = "—"
    sample_rate: int = 16000
    channels: int = 1
    auth_status: str = "unknown"
    settings_ok: bool = False
    settings_error: str | None = None
    callbacks: int = 0
    frames: int = 0
    peak: float = 0.0
    rms: float = 0.0
    status_flags: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "device_index": self.device_index,
            "device_name": self.device_name,
            "host_api": self.host_api,
            "sample_rate": self.sample_rate,
            "channels": self.channels,
            "auth_status": self.auth_status,
            "settings_ok": self.settings_ok,
            "settings_error": self.settings_error,
            "callbacks": self.callbacks,
            "frames": self.frames,
            "peak": round(self.peak, 6),
            "rms": round(self.rms, 6),
            "status_flags": list(self.status_flags),
        }


def microphone_auth_status() -> str:
    """Return AVFoundation mic authorization for this process."""
    try:
        import AVFoundation  # type: ignore

        status = int(
            AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(
                AVFoundation.AVMediaTypeAudio
            )
        )
        return {0: "notDetermined", 1: "restricted", 2: "denied", 3: "authorized"}.get(
            status, "unknown"
        )
    except Exception as exc:  # noqa: BLE001
        return f"unavailable ({type(exc).__name__})"


def _resample(audio: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    if audio.size == 0 or src_rate == dst_rate:
        return audio.astype(np.float32, copy=False)
    duration = float(audio.shape[0]) / float(src_rate)
    dst_len = max(1, int(round(duration * dst_rate)))
    x_old = np.linspace(0.0, 1.0, num=audio.shape[0], endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=dst_len, endpoint=False)
    return np.interp(x_new, x_old, audio.astype(np.float32)).astype(np.float32)


class MicRecorder:
    """PortAudio capture via sounddevice (lazy-imported on start)."""

    def __init__(
        self,
        *,
        target_sample_rate: int = 16000,
        max_seconds: float = 15.0,
        channels: int = 1,
    ) -> None:
        self.target_sample_rate = int(target_sample_rate)
        self.max_seconds = float(max_seconds)
        self.channels = int(channels)
        self.diagnostics = MicDiagnostics(sample_rate=self.target_sample_rate, channels=self.channels)
        self._stream = None
        self._frames: list[np.ndarray] = []
        self._device_rate = self.target_sample_rate
        self._recording = False
        self._level = 0.0
        self._rms = 0.0
        self._started_at = 0.0
        self._on_level: Callable[[float], None] | None = None
        self._callback_count = 0
        self._lock = threading.Lock()

    @property
    def recording(self) -> bool:
        return self._recording

    @property
    def level(self) -> float:
        return self._level

    @property
    def rms(self) -> float:
        return self._rms

    @property
    def elapsed(self) -> float:
        if not self._started_at:
            return 0.0
        return max(0.0, time.monotonic() - self._started_at)

    def refresh_device_info(self) -> MicDiagnostics:
        import sounddevice as sd  # lazy

        auth = microphone_auth_status()
        settings_ok = True
        settings_error: str | None = None
        try:
            info = sd.query_devices(kind="input")
            index = int(info["index"]) if "index" in info else None
            if index is None:
                index = int(sd.default.device[0]) if sd.default.device else 0
                info = sd.query_devices(index)
            host = sd.query_hostapis(int(info["hostapi"]))["name"]
            rate = int(float(info["default_samplerate"]))
            try:
                sd.check_input_settings(
                    device=index,
                    channels=self.channels,
                    samplerate=self.target_sample_rate,
                    dtype="float32",
                )
            except Exception as exc:  # noqa: BLE001
                settings_ok = False
                settings_error = str(exc)
            self.diagnostics = MicDiagnostics(
                device_index=int(index),
                device_name=str(info.get("name", "—")),
                host_api=str(host),
                sample_rate=rate,
                channels=self.channels,
                auth_status=auth,
                settings_ok=settings_ok,
                settings_error=settings_error,
            )
        except Exception as exc:  # noqa: BLE001
            self.diagnostics = MicDiagnostics(
                auth_status=auth,
                settings_ok=False,
                settings_error=str(exc),
                channels=self.channels,
            )
        return self.diagnostics

    def start(self, on_level: Callable[[float], None] | None = None) -> None:
        import sounddevice as sd  # lazy

        if self._recording:
            raise RuntimeError("Already recording")
        self.refresh_device_info()
        self._on_level = on_level
        self._frames = []
        self._callback_count = 0
        self.diagnostics.callbacks = 0
        self.diagnostics.frames = 0
        self.diagnostics.peak = 0.0
        self.diagnostics.rms = 0.0
        self.diagnostics.status_flags = []

        device = self.diagnostics.device_index
        # Prefer device native rate if input settings rejected target rate.
        rate = self.target_sample_rate
        if not self.diagnostics.settings_ok:
            rate = int(self.diagnostics.sample_rate or self.target_sample_rate)
        self._device_rate = rate

        def callback(indata, frames, time_info, status) -> None:  # noqa: ANN001
            self._callback_count += 1
            self.diagnostics.callbacks = self._callback_count
            self.diagnostics.frames += int(frames)
            if status:
                self.diagnostics.status_flags.append(str(status))
            mono = indata.copy()
            if mono.ndim > 1:
                mono = mono.mean(axis=1)
            mono = mono.reshape(-1)
            peak = float(np.max(np.abs(mono))) if mono.size else 0.0
            rms = float(np.sqrt(np.mean(np.square(mono)))) if mono.size else 0.0
            self._level = peak
            self._rms = rms
            self.diagnostics.peak = max(self.diagnostics.peak, peak)
            self.diagnostics.rms = max(self.diagnostics.rms, rms)
            with self._lock:
                self._frames.append(mono.astype(np.float32, copy=False))
            if self._on_level is not None:
                try:
                    self._on_level(peak)
                except Exception:  # noqa: BLE001
                    pass

        self._stream = sd.InputStream(
            device=device,
            samplerate=rate,
            channels=self.channels,
            dtype="float32",
            blocksize=1024,
            callback=callback,
        )
        self._stream.start()
        self._started_at = time.monotonic()
        self._recording = True

    def stop(self) -> np.ndarray:
        if not self._recording:
            return np.zeros(0, dtype=np.float32)
        try:
            if self._stream is not None:
                self._stream.stop()
                self._stream.close()
        finally:
            self._stream = None
            self._recording = False
            self._started_at = 0.0
            self._level = 0.0
            self._rms = 0.0

        with self._lock:
            chunks = list(self._frames)
            self._frames = []
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        audio = np.concatenate(chunks)
        if self._device_rate != self.target_sample_rate:
            audio = _resample(audio, self._device_rate, self.target_sample_rate)
        # Soft clip pathological peaks from float conversion noise.
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if peak > 0.0001:
            audio = audio.astype(np.float32, copy=False)
        max_samples = int(self.max_seconds * self.target_sample_rate)
        if audio.shape[0] > max_samples:
            audio = audio[-max_samples:]
        return audio.astype(np.float32, copy=False)

    def cancel(self) -> None:
        try:
            self.stop()
        except Exception:  # noqa: BLE001
            self._recording = False
            self._stream = None
            with self._lock:
                self._frames = []

    def silence_diagnosis(self) -> str:
        d = self.diagnostics
        if d.auth_status == "denied":
            return (
                "Mic stream active but OS auth=denied (digital silence). "
                "Enable Microphone for Terminal.app (process parent) and/or Python "
                "in System Settings → Privacy & Security → Microphone."
            )
        if d.auth_status == "notDetermined":
            return "Microphone permission not determined yet — macOS should prompt on record."
        if d.callbacks == 0:
            return "No audio callbacks received."
        if d.peak < 0.0001:
            return (
                f"Callbacks={d.callbacks} but peak=0 on '{d.device_name}'. "
                "Not a dead PortAudio device; check mute/input volume or TCC."
            )
        return "Recording levels look non-zero."
