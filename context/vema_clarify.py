"""Pending Maestro clarification state (RAM-only).

Prepared for Smart Session Resolver clarify flows. No unverified endpoints.
"""

from __future__ import annotations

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
