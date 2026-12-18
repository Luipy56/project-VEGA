"""RAM-only temporal context buffer with expire, clear, and size caps.

Thread-safe for concurrent append vs clear (listen worker vs UI).
Does not write to disk. Never logs fragment text at INFO.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable, Sequence

_log = logging.getLogger("vega.context")

_WS_RE = re.compile(r"\s+")


def _normalize_text(text: str) -> str:
    return _WS_RE.sub(" ", text.strip().casefold())


@dataclass(frozen=True)
class TemporalFragment:
    """One finalized transcript fragment retained for short-lived context."""

    ts: float
    text: str
    engine: str
    segment_id: int
    source: str = "ambient"
    utterance_id: str = ""


@dataclass(frozen=True)
class ContextConfig:
    """Settings for TemporalBuffer (mirrors config.toml [context])."""

    enabled: bool = True
    retention_seconds: float = 1800.0
    segment_gap_seconds: float = 8.0
    hard_gap_seconds: float = 120.0
    dedupe_seconds: float = 1.5
    max_fragments: int = 500
    max_chars: int = 80_000
    # Hybrid initial retrieve (FEAT 2502); used by answer/orchestration callers.
    min_fragments: int = 5
    target_context_chars: int = 3200
    max_initial_context_chars: int = 5600
    estimated_chars_per_token: int = 4

    @classmethod
    def from_mapping(cls, raw: dict | None) -> ContextConfig:
        data = raw or {}
        return cls(
            enabled=bool(data.get("enabled", True)),
            retention_seconds=float(data.get("retention_seconds", 1800.0)),
            segment_gap_seconds=float(data.get("segment_gap_seconds", 8.0)),
            hard_gap_seconds=float(data.get("hard_gap_seconds", 120.0)),
            dedupe_seconds=float(data.get("dedupe_seconds", 1.5)),
            max_fragments=int(data.get("max_fragments", 500)),
            max_chars=int(data.get("max_chars", 80_000)),
            min_fragments=int(data.get("min_fragments", 5)),
            target_context_chars=int(data.get("target_context_chars", 3200)),
            max_initial_context_chars=int(
                data.get("max_initial_context_chars", 5600)
            ),
            estimated_chars_per_token=int(
                data.get("estimated_chars_per_token", 4)
            ),
        )


class TemporalBuffer:
    """Rolling in-memory buffer of timestamped transcript fragments."""

    def __init__(
        self,
        config: ContextConfig | None = None,
        *,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._cfg = config or ContextConfig()
        self._clock = clock or time.time
        self._lock = threading.RLock()
        self._fragments: list[TemporalFragment] = []
        self._next_segment_id = 1
        self._last_ts: float | None = None
        self._last_norm: str | None = None

    @property
    def config(self) -> ContextConfig:
        return self._cfg

    def configure(self, config: ContextConfig) -> None:
        """Replace config (e.g. after Settings change). Does not clear."""
        with self._lock:
            self._cfg = config

    def append(
        self,
        text: str,
        *,
        engine: str = "",
        ts: float | None = None,
        source: str = "ambient",
        utterance_id: str = "",
    ) -> TemporalFragment | None:
        """Append a finalized utterance. Returns the fragment, or None if skipped.

        Skips when disabled, empty, or within the dedupe window for the same text.
        Always expires and enforces hard caps under the lock.
        """
        with self._lock:
            if not self._cfg.enabled:
                return None
            stamp = float(self._clock() if ts is None else ts)
            cleaned = text.strip()
            if not cleaned:
                return None
            norm = _normalize_text(cleaned)
            if (
                self._last_norm is not None
                and norm == self._last_norm
                and self._last_ts is not None
                and (stamp - self._last_ts) <= self._cfg.dedupe_seconds
            ):
                _log.debug(
                    "context.append.dedupe skipped_chars=%s gap=%.3f",
                    len(cleaned),
                    stamp - self._last_ts,
                )
                return None

            segment_id = self._next_segment_id
            if self._last_ts is not None:
                gap = stamp - self._last_ts
                if gap >= self._cfg.segment_gap_seconds:
                    self._next_segment_id += 1
                    segment_id = self._next_segment_id

            frag = TemporalFragment(
                ts=stamp,
                text=cleaned,
                engine=engine or "",
                segment_id=segment_id,
                source=(source or "ambient").strip() or "ambient",
                utterance_id=(utterance_id or "").strip(),
            )
            self._fragments.append(frag)
            self._last_ts = stamp
            self._last_norm = norm
            dropped = self._expire_locked(stamp)
            dropped += self._enforce_caps_locked()
            _log.debug(
                "context.append ok chars=%s segment=%s dropped=%s size=%s",
                len(cleaned),
                segment_id,
                dropped,
                len(self._fragments),
            )
            return frag

    def expire(self, now: float | None = None) -> int:
        """Drop fragments older than retention. Returns count removed."""
        with self._lock:
            stamp = float(self._clock() if now is None else now)
            return self._expire_locked(stamp)

    def clear(self) -> None:
        """Remove all fragments and reset segment / dedupe state."""
        with self._lock:
            n = len(self._fragments)
            self._fragments.clear()
            self._next_segment_id = 1
            self._last_ts = None
            self._last_norm = None
            _log.debug("context.clear removed=%s", n)

    def list(self) -> list[TemporalFragment]:
        """Return a snapshot of current fragments (oldest first)."""
        with self._lock:
            return list(self._fragments)

    def __len__(self) -> int:
        with self._lock:
            return len(self._fragments)

    def total_chars(self) -> int:
        with self._lock:
            return sum(len(f.text) for f in self._fragments)

    def _expire_locked(self, now: float) -> int:
        cutoff = now - self._cfg.retention_seconds
        if not self._fragments:
            return 0
        keep = [f for f in self._fragments if f.ts >= cutoff]
        dropped = len(self._fragments) - len(keep)
        if dropped:
            self._fragments = keep
        return dropped

    def _enforce_caps_locked(self) -> int:
        """Drop oldest fragments until under max_fragments and max_chars."""
        dropped = 0
        max_f = max(0, self._cfg.max_fragments)
        max_c = max(0, self._cfg.max_chars)

        while self._fragments and len(self._fragments) > max_f:
            self._fragments.pop(0)
            dropped += 1

        while self._fragments and sum(len(f.text) for f in self._fragments) > max_c:
            self._fragments.pop(0)
            dropped += 1

        return dropped


def fragments_as_dicts(frags: Sequence[TemporalFragment]) -> list[dict]:
    """Test/debug helper — not used for persistence."""
    return [
        {
            "ts": f.ts,
            "text": f.text,
            "engine": f.engine,
            "segment_id": f.segment_id,
            "source": getattr(f, "source", "ambient"),
            "utterance_id": getattr(f, "utterance_id", ""),
        }
        for f in frags
    ]
