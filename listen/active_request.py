"""ActiveRequestBuffer — CURRENT_REQUEST capture for Extended Voice Mode.

RAM-only, one active request. Distinct from TemporalBuffer (HISTORICAL_CONTEXT).
Partials are UI-only; the buffer body stores finalized fragments.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass


# idle → capturing → submitting → completed | cancelled | error
STATES = frozenset(
    {"idle", "capturing", "submitting", "completed", "cancelled", "error"}
)


@dataclass
class ActiveRequestSnapshot:
    state: str
    text: str
    partial: str
    elapsed_s: float
    char_count: int
    error: str | None
    started_at: float | None


class ActiveRequestBuffer:
    """Accumulate finalized ASR fragments for one extended request."""

    def __init__(
        self,
        *,
        max_seconds: float = 180.0,
        max_chars: int = 8000,
        inactivity_seconds: float = 45.0,
    ) -> None:
        self.max_seconds = float(max_seconds)
        self.max_chars = int(max_chars)
        self.inactivity_seconds = float(inactivity_seconds)
        self._lock = threading.Lock()
        self._state = "idle"
        self._fragments: list[str] = []
        self._partial = ""
        self._started_at: float | None = None
        self._last_final_at: float | None = None
        self._error: str | None = None
        self._submitted = False

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    def is_capturing(self) -> bool:
        with self._lock:
            return self._state == "capturing"

    def is_active(self) -> bool:
        """True while capture UI should stay visible (capturing or limit error)."""
        with self._lock:
            return self._state in {"capturing", "error", "submitting"}

    def snapshot(self, *, now: float | None = None) -> ActiveRequestSnapshot:
        now = time.monotonic() if now is None else now
        with self._lock:
            elapsed = 0.0
            if self._started_at is not None and self._state != "idle":
                elapsed = max(0.0, now - self._started_at)
            text = self._assembled_unlocked()
            return ActiveRequestSnapshot(
                state=self._state,
                text=text,
                partial=self._partial,
                elapsed_s=elapsed,
                char_count=len(text),
                error=self._error,
                started_at=self._started_at,
            )

    def start(self, *, now: float | None = None) -> bool:
        """Enter capturing. Returns False if already mid-flight."""
        now = time.monotonic() if now is None else now
        with self._lock:
            if self._state in {"capturing", "submitting"}:
                return False
            self._state = "capturing"
            self._fragments = []
            self._partial = ""
            self._started_at = now
            self._last_final_at = now
            self._error = None
            self._submitted = False
            return True

    def set_partial(self, text: str) -> None:
        with self._lock:
            if self._state != "capturing":
                return
            self._partial = (text or "").strip()

    def append_final(
        self, text: str, *, now: float | None = None, allow_error: bool = False
    ) -> bool:
        """Append a finalized fragment. Ignores empty / wrong-state.

        When ``allow_error`` is True, also accepts a trailing finish fragment while
        state is ``error`` (limit already surfaced; Send/finish still allowed).
        Char/duration limits are enforced by ``check_limits`` (surface, do not
        silent-drop); this method does not truncate.
        """
        now = time.monotonic() if now is None else now
        piece = (text or "").strip()
        if not piece:
            return False
        with self._lock:
            if self._state == "capturing":
                pass
            elif allow_error and self._state == "error":
                pass
            else:
                return False
            merged = _dedupe_overlap(self._assembled_unlocked(), piece)
            self._fragments = [merged] if merged else []
            self._partial = ""
            self._last_final_at = now
            return True

    def begin_submit(self) -> str | None:
        """Transition capturing→submitting and return assembled text once.

        Returns None if already submitted or not capturing/error-with-text.
        """
        with self._lock:
            if self._submitted:
                return None
            if self._state not in {"capturing", "error"}:
                return None
            text = self._assembled_unlocked().strip()
            if not text:
                self._state = "cancelled"
                self._partial = ""
                self._error = None
                return None
            self._submitted = True
            self._state = "submitting"
            self._partial = ""
            return text

    def mark_completed(self) -> None:
        with self._lock:
            if self._state == "submitting":
                self._state = "completed"
            self._partial = ""

    def mark_submit_error(self, message: str) -> None:
        with self._lock:
            self._state = "error"
            self._error = message or "submit_failed"
            self._submitted = False

    def cancel(self) -> bool:
        """Discard capture. Returns True if there was something to cancel."""
        with self._lock:
            if self._state not in {"capturing", "error", "submitting"}:
                self._reset_idle_unlocked()
                return False
            # Never allow a second submit after cancel mid-submit.
            was_active = self._state != "idle"
            self._state = "cancelled"
            self._fragments = []
            self._partial = ""
            self._error = None
            self._submitted = True  # block late finish
            self._started_at = None
            self._last_final_at = None
            return was_active

    def reset_idle(self) -> None:
        with self._lock:
            self._reset_idle_unlocked()

    def check_limits(self, *, now: float | None = None) -> str | None:
        """If a limit is hit while capturing, set error and return reason code.

        Does not discard text — UI can still Send / Cancel.
        """
        now = time.monotonic() if now is None else now
        with self._lock:
            if self._state != "capturing":
                return self._error if self._state == "error" else None
            reasons: list[str] = []
            if self._started_at is not None and (now - self._started_at) >= self.max_seconds:
                reasons.append("max_duration")
            text = self._assembled_unlocked()
            if len(text) >= self.max_chars:
                reasons.append("max_chars")
            if (
                self._last_final_at is not None
                and (now - self._last_final_at) >= self.inactivity_seconds
            ):
                reasons.append("inactivity")
            if not reasons:
                return None
            reason = "+".join(reasons)
            self._state = "error"
            self._error = reason
            self._partial = ""
            return reason

    def _assembled_unlocked(self) -> str:
        return " ".join(p for p in self._fragments if p).strip()

    def _reset_idle_unlocked(self) -> None:
        self._state = "idle"
        self._fragments = []
        self._partial = ""
        self._started_at = None
        self._last_final_at = None
        self._error = None
        self._submitted = False


def _dedupe_overlap(previous: str, new: str) -> str:
    """Merge ``new`` onto ``previous``, dropping duplicated tail/head overlap."""
    prev = (previous or "").strip()
    nxt = (new or "").strip()
    if not nxt:
        return prev
    if not prev:
        return nxt
    if nxt == prev:
        return prev
    if prev.endswith(nxt):
        return prev
    if nxt.startswith(prev):
        return nxt
    # Character overlap: longest suffix of prev that is a prefix of nxt.
    max_k = min(len(prev), len(nxt))
    for k in range(max_k, 0, -1):
        if prev[-k:].casefold() == nxt[:k].casefold():
            return (prev + nxt[k:]).strip()
    # Word-level: if nxt repeats the last few words of prev, skip them.
    prev_words = prev.split()
    nxt_words = nxt.split()
    max_w = min(len(prev_words), len(nxt_words))
    for w in range(max_w, 0, -1):
        if [x.casefold() for x in prev_words[-w:]] == [
            x.casefold() for x in nxt_words[:w]
        ]:
            return (" ".join(prev_words + nxt_words[w:])).strip()
    return f"{prev} {nxt}".strip()
