"""Pending Maestro clarification state (RAM-only).

Prepared for Smart Session Resolver clarify flows. No unverified endpoints.
"""

from __future__ import annotations

import re

import threading
import time
from dataclasses import dataclass, field
from typing import Any


@dataclass
class PendingClarification:
    request_id: str
    prompt: str
    message: str
    candidates: list[dict[str, Any]] = field(default_factory=list)
    created_at: float = 0.0
    original_user_text: str = ""


_lock = threading.RLock()
_pending: PendingClarification | None = None


def clear_pending_clarification() -> None:
    global _pending
    with _lock:
        _pending = None


def set_pending_clarification(item: PendingClarification) -> None:
    global _pending
    with _lock:
        if item.created_at <= 0:
            item.created_at = time.time()
        _pending = item


def get_pending_clarification() -> PendingClarification | None:
    with _lock:
        return _pending


def take_pending_clarification() -> PendingClarification | None:
    global _pending
    with _lock:
        item = _pending
        _pending = None
        return item


def candidate_ref(item: dict[str, Any]) -> str:
    """Opaque Maestro session_ref from a clarify candidate payload."""
    if not isinstance(item, dict):
        return ""
    for key in ("ref", "session_ref", "sessionRef"):
        raw = str(item.get(key) or "").strip()
        if raw:
            return raw
    nested = item.get("session")
    if isinstance(nested, dict):
        for key in ("ref", "session_ref"):
            raw = str(nested.get(key) or "").strip()
            if raw:
                return raw
    return ""


_ORDINAL_WORDS: dict[str, int] = {
    "1": 0,
    "one": 0,
    "first": 0,
    "primero": 0,
    "primera": 0,
    "2": 1,
    "two": 1,
    "second": 1,
    "segundo": 1,
    "segunda": 1,
    "3": 2,
    "three": 2,
    "third": 2,
    "tercero": 2,
    "tercera": 2,
    "4": 3,
    "four": 3,
    "fourth": 3,
    "cuarto": 3,
    "cuarta": 3,
    "5": 4,
    "five": 4,
    "fifth": 4,
    "quinto": 4,
    "quinta": 4,
}


def pick_candidate_index_from_voice(text: str, *, n: int) -> int | None:
    """Map a short voice reply to a 0-based candidate index, or None.

    Intentional narrow parser for clarify follow-ups only (not a session resolver).
    """
    if n <= 0:
        return None
    raw = (text or "").strip().casefold()
    if not raw or len(raw) > 80:
        return None
    # option/número N
    m = re.search(r"(?:option|opción|opcion|número|numero|#)\s*([1-5])\b", raw)
    if m:
        idx = int(m.group(1)) - 1
        return idx if 0 <= idx < n else None
    # the/el Nth (one)
    m = re.search(
        r"\b(?:the|el|la)?\s*"
        r"(first|second|third|fourth|fifth|primero|primera|segundo|segunda|"
        r"tercero|tercera|cuarto|cuarta|quinto|quinta|one|two|three|four|five|[1-5])"
        r"(?:\s+(?:one|uno|una))?\b",
        raw,
    )
    if m:
        key = m.group(1)
        if key in _ORDINAL_WORDS:
            idx = _ORDINAL_WORDS[key]
            return idx if 0 <= idx < n else None
    # bare ordinal word / digit for very short replies
    if raw in _ORDINAL_WORDS:
        idx = _ORDINAL_WORDS[raw]
        return idx if 0 <= idx < n else None
    return None


def try_voice_select_pending(text: str) -> tuple[PendingClarification, str] | None:
    """If pending clarify + short ordinal voice, return (pending, session_ref)."""
    pending = get_pending_clarification()
    if pending is None or not pending.candidates:
        return None
    idx = pick_candidate_index_from_voice(text, n=len(pending.candidates))
    if idx is None:
        return None
    ref = candidate_ref(pending.candidates[idx])
    if not ref:
        return None
    taken = take_pending_clarification()
    if taken is None:
        return None
    return taken, ref
