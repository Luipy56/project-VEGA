"""Speech consumers for the PoC (mock + optional Qwen3-TTS Reference B)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class MockSpeech:
    """Records ordered speak calls without loading TTS."""

    calls: list[dict[str, Any]] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def __call__(self, text: str, kind: str) -> None:
        with self.lock:
            self.calls.append(
                {"t_mono": time.monotonic(), "kind": kind, "text": text, "chars": len(text)}
            )

    def summary(self) -> dict[str, Any]:
        with self.lock:
            return {
                "count": len(self.calls),
                "kinds": [c["kind"] for c in self.calls],
                "texts": [c["text"][:120] for c in self.calls],
            }


def make_qwen3_consumer(prompt_config: dict[str, Any] | None = None):
    """Optional real TTS via existing VEGA adapter (Reference B). One holder only."""
    from context.tts_qwen3 import Qwen3TtsBackend, qwen3_config, qwen3_enabled

    cfg_raw = prompt_config or {}
    if not qwen3_enabled(cfg_raw):
        raise RuntimeError("tts_qwen3 not enabled in config (need config.local.toml)")
    qc = qwen3_config(cfg_raw)
    backend = Qwen3TtsBackend(cfg=qc, prompt_config=cfg_raw)

    def _speak(text: str, kind: str) -> None:
        backend.speak(text)

    return _speak, backend
