"""Lightweight energy-based VAD for Always Listening (no PyTorch).

Silero/ONNX remains optional future work; this keeps deps at sounddevice+numpy.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import time
from typing import Deque

import numpy as np


@dataclass
class VadSegment:
    audio: np.ndarray
    started_at: float
    ended_at: float
    peak_rms: float


class EnergyVad:
    def __init__(
        self,
        *,
        sample_rate: int = 16000,
        frame_ms: float = 30.0,
        start_rms: float = 0.012,
        end_rms: float = 0.008,
        end_silence_ms: float = 1000.0,
        min_speech_ms: float = 280.0,
        max_speech_ms: float = 12000.0,
        preroll_ms: float = 300.0,
    ) -> None:
        self.sample_rate = int(sample_rate)
        self.frame_samples = max(1, int(self.sample_rate * frame_ms / 1000.0))
        self.start_rms = float(start_rms)
        self.end_rms = float(end_rms)
        self.end_silence_s = float(end_silence_ms) / 1000.0
        self.min_speech_s = float(min_speech_ms) / 1000.0
        self.max_speech_s = float(max_speech_ms) / 1000.0
        self.preroll_frames = max(1, int(preroll_ms / frame_ms))
        self._pending: Deque[np.ndarray] = deque()
        self._preroll: Deque[np.ndarray] = deque(maxlen=self.preroll_frames)
        self._in_speech = False
        self._speech_frames: list[np.ndarray] = []
        self._speech_started = 0.0
        self._last_voice = 0.0
        self._peak = 0.0
        self._carry = np.zeros(0, dtype=np.float32)

    @property
    def in_speech(self) -> bool:
        return self._in_speech

    def reset(self) -> None:
        self._pending.clear()
        self._preroll.clear()
        self._in_speech = False
        self._speech_frames = []
        self._speech_started = 0.0
        self._last_voice = 0.0
        self._peak = 0.0
        self._carry = np.zeros(0, dtype=np.float32)

    def push(self, audio: np.ndarray, *, now: float | None = None) -> list[VadSegment]:
        """Feed PCM float32 mono; return zero or more completed segments."""
        now = time.monotonic() if now is None else now
        if audio.size == 0:
            return []
        mono = np.asarray(audio, dtype=np.float32).reshape(-1)
        if self._carry.size:
            mono = np.concatenate([self._carry, mono])
        out: list[VadSegment] = []
        idx = 0
        while idx + self.frame_samples <= mono.size:
            frame = mono[idx : idx + self.frame_samples]
            idx += self.frame_samples
            rms = float(np.sqrt(np.mean(np.square(frame)))) if frame.size else 0.0
            voiced = rms >= (self.end_rms if self._in_speech else self.start_rms)
            if not self._in_speech:
                self._preroll.append(frame.copy())
                if voiced:
                    self._in_speech = True
                    self._speech_started = now
                    self._last_voice = now
                    self._peak = rms
                    self._speech_frames = [f.copy() for f in self._preroll]
            else:
                self._speech_frames.append(frame.copy())
                self._peak = max(self._peak, rms)
                if voiced:
                    self._last_voice = now
                lived = now - self._speech_started
                silent = now - self._last_voice
                if silent >= self.end_silence_s or lived >= self.max_speech_s:
                    seg = self._close(now)
                    if seg is not None:
                        out.append(seg)
        self._carry = mono[idx:].copy()
        return out

    def _close(self, now: float) -> VadSegment | None:
        frames = self._speech_frames
        self._in_speech = False
        self._speech_frames = []
        self._preroll.clear()
        if not frames:
            return None
        audio = np.concatenate(frames).astype(np.float32, copy=False)
        dur = float(audio.size) / float(self.sample_rate)
        if dur < self.min_speech_s:
            return None
        return VadSegment(audio=audio, started_at=self._speech_started, ended_at=now, peak_rms=self._peak)
