"""RAM-only MRU of recent Maestro work session references (VEGA-side).

Opaque refs returned by Maestro. Local aliases (recent_1…) for Qwen only.
Not a second session resolver. Cleared with privacy / orchestration clear.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any


DEFAULT_MAX_RECENT = 5
DEFAULT_TTL_SECONDS = 6 * 3600


@dataclass(frozen=True)
class RecentMaestroSession:
    local_alias: str
    session_ref: str
    topic: str
    last_used_at: float
    request_id: str = ""

    def to_prompt_dict(self) -> dict[str, str]:
        """Compact, privacy-safe description for Qwen (no raw Discord history)."""
        topic = (self.topic or "").strip()
        if len(topic) > 80:
            topic = topic[:77].rstrip() + "..."
        return {
            "alias": self.local_alias,
            "topic": topic or "(untitled)",
        }


class MaestroSessionCache:
    """Bounded MRU ring. Thread-safe. RAM only."""

    def __init__(
        self,
        *,
        max_entries: int = DEFAULT_MAX_RECENT,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
    ) -> None:
        self._max = max(1, int(max_entries))
        self._ttl = max(60.0, float(ttl_seconds))
        self._lock = threading.RLock()
        self._items: list[RecentMaestroSession] = []

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def _purge_locked(self, now: float) -> None:
        self._items = [
            it for it in self._items if (now - float(it.last_used_at)) <= self._ttl
        ]

    def list_for_prompt(self) -> list[dict[str, str]]:
        now = time.time()
        with self._lock:
            self._purge_locked(now)
            return [it.to_prompt_dict() for it in self._items]

    def resolve_alias(self, alias: str | None) -> str | None:
        """Map recent_N → opaque session_ref, or None if missing/expired."""
        raw = (alias or "").strip().casefold()
        if not raw:
            return None
        now = time.time()
        with self._lock:
            self._purge_locked(now)
            for it in self._items:
                if it.local_alias.casefold() == raw:
                    return it.session_ref
        return None

    def remember(
        self,
        *,
        session_ref: str,
        topic: str = "",
        request_id: str = "",
        ts: float | None = None,
    ) -> RecentMaestroSession | None:
        """Insert/refresh after Maestro returns a canonical session_ref."""
        ref = (session_ref or "").strip()
        if not ref:
            return None
        now = float(ts if ts is not None else time.time())
        topic_s = (topic or "").strip()
        with self._lock:
            self._purge_locked(now)
            # Drop duplicate refs (move to front).
            self._items = [it for it in self._items if it.session_ref != ref]
            # Rebuild aliases newest-first: recent_1 is most recent.
            entry = RecentMaestroSession(
                local_alias="recent_1",
                session_ref=ref,
                topic=topic_s,
                last_used_at=now,
                request_id=(request_id or "").strip(),
            )
            self._items.insert(0, entry)
            if len(self._items) > self._max:
                self._items = self._items[: self._max]
            # Re-alias
            rebuilt: list[RecentMaestroSession] = []
            for i, it in enumerate(self._items):
                rebuilt.append(
                    RecentMaestroSession(
                        local_alias=f"recent_{i + 1}",
                        session_ref=it.session_ref,
                        topic=it.topic,
                        last_used_at=it.last_used_at,
                        request_id=it.request_id,
                    )
                )
            self._items = rebuilt
            return self._items[0]

    def snapshot(self) -> list[dict[str, Any]]:
        """Test/diagnostics (no secrets beyond opaque refs)."""
        with self._lock:
            return [
                {
                    "local_alias": it.local_alias,
                    "session_ref": it.session_ref,
                    "topic": it.topic,
                    "last_used_at": it.last_used_at,
                    "request_id": it.request_id,
                }
                for it in self._items
            ]


_cache_lock = threading.RLock()
_default_cache: MaestroSessionCache | None = None


def get_maestro_session_cache() -> MaestroSessionCache:
    global _default_cache
    with _cache_lock:
        if _default_cache is None:
            _default_cache = MaestroSessionCache()
        return _default_cache


def reset_maestro_session_cache_for_tests() -> MaestroSessionCache:
    global _default_cache
    with _cache_lock:
        _default_cache = MaestroSessionCache()
        return _default_cache


def clear_maestro_session_cache() -> None:
    get_maestro_session_cache().clear()
