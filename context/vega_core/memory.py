"""Three-way memory separation for VEGA Core (RAM only)."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable


ClockFn = Callable[[], float]


def format_context_time(ts: float | None) -> str:
    """Local HH:MM:SS for wall clocks; simulated clocks use the same layout."""
    if ts is None:
        return ""
    try:
        value = float(ts)
    except (TypeError, ValueError):
        return ""
    if value >= 1_000_000_000:
        return time.strftime("%H:%M:%S", time.localtime(value))
    total = max(0, int(value))
    hours = total // 3600
    minutes = (total % 3600) // 60
    seconds = total % 60
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def format_observation(ts: float | None, text: str, provenance: str) -> str:
    clock = format_context_time(ts)
    body = (text or "").strip()
    if clock:
        return f"{clock} {provenance}: {body}"
    return f"{provenance}: {body}"


def monotonic_clock() -> float:
    """Real monotonic timing for future live use."""
    return time.monotonic()


@dataclass
class ConversationMemory:
    """Chronological cleaned user/assistant exchanges.

    Silent and operation-only turns are preserved as explicit markers so
    compaction keeps turn boundaries instead of dropping empty slots.
    """

    messages: list[dict[str, Any]] = field(default_factory=list)
    clock_fn: ClockFn | None = None

    def now(self) -> float:
        if self.clock_fn is not None:
            return float(self.clock_fn())
        return time.time()

    def _stamp(self, role: str, content: str) -> dict[str, Any]:
        return {"role": role, "content": content, "ts": self.now()}

    def add_user(self, text: str) -> None:
        cleaned = (text or "").strip()
        if cleaned:
            self.messages.append(self._stamp("user", cleaned))
        else:
            self.messages.append(self._stamp("user", "[empty_user_turn]"))

    def add_assistant(
        self,
        *,
        speech: str | None,
        display: str | None,
        silent: bool = False,
        operation_only: bool = False,
    ) -> None:
        content = speech if speech is not None else display
        if content is not None and str(content).strip():
            self.messages.append(self._stamp("assistant", str(content).strip()))
            return
        if operation_only:
            self.messages.append(self._stamp("assistant", "[operation_turn_no_speech]"))
            return
        if silent:
            self.messages.append(self._stamp("assistant", "[silent_turn]"))

    def add_verified_result(self, summary: str) -> None:
        text = (summary or "").strip()
        if text:
            self.messages.append(
                self._stamp("assistant", f"[verified_operation_result]\n{text}")
            )

    def add_failure_marker(self, reason: str) -> None:
        text = (reason or "operation_failed").strip()
        self.messages.append(self._stamp("assistant", f"[operation_failure]\n{text}"))


@dataclass
class AmbientMemory:
    """Bounded untrusted ambient fragments (TemporalBuffer-shaped).

    `clock_fn` is injectable for offline tests. Live path can pass
    `monotonic_clock` or a product TemporalBuffer adapter.
    """

    fragments: list[tuple[float, str]] = field(default_factory=list)
    retention_s: float = 1800.0
    max_fragments: int = 50
    clock: float = 0.0
    enabled: bool = True
    clock_fn: ClockFn | None = None

    def now(self) -> float:
        if self.clock_fn is not None:
            return float(self.clock_fn())
        return float(self.clock)

    def advance(self, dt: float = 1.0) -> None:
        if self.clock_fn is None:
            self.clock += float(dt)
        self.expire()

    def set_clock(self, value: float) -> None:
        """Set simulated clock (offline). Ignored when clock_fn is bound."""
        if self.clock_fn is None:
            self.clock = float(value)
            self.expire()

    def append(self, text: str, *, ts: float | None = None) -> None:
        if not self.enabled:
            return
        t = (text or "").strip()
        if not t:
            return
        if self.fragments and self.fragments[-1][1] == t:
            return
        stamp = self.now() if ts is None else float(ts)
        self.fragments.append((stamp, t))
        if len(self.fragments) > self.max_fragments:
            self.fragments = self.fragments[-self.max_fragments :]
        self.expire()

    def expire(self) -> None:
        cut = self.now() - self.retention_s
        self.fragments = [(ts, s) for ts, s in self.fragments if ts >= cut]

    def clear(self) -> None:
        self.fragments.clear()

    def recent_fragments(
        self, *, limit: int = 8, max_chars: int = 1200
    ) -> list[tuple[float, str]]:
        if not self.enabled or not self.fragments:
            return []
        chosen: list[tuple[float, str]] = []
        size = 0
        for ts, s in reversed(self.fragments[-limit:]):
            if size + len(s) + 1 > max_chars:
                break
            chosen.append((ts, s))
            size += len(s) + 1
        chosen.reverse()
        return chosen

    def pack_recent(self, *, limit: int = 8, max_chars: int = 1200) -> str:
        parts = [
            format_observation(ts, text, "AMBIENT")
            for ts, text in self.recent_fragments(limit=limit, max_chars=max_chars)
        ]
        return "\n".join(parts)


@dataclass
class TemporalBufferAdapter:
    """Thin adapter shape for future product TemporalBuffer wiring.

    Not used offline. Keeps a single append/pack/clear surface.
    """

    ambient: AmbientMemory

    def append(self, text: str) -> None:
        self.ambient.append(text)

    def pack_recent(self, **kwargs: Any) -> str:
        return self.ambient.pack_recent(**kwargs)

    def clear(self) -> None:
        self.ambient.clear()

    def advance(self, dt: float = 1.0) -> None:
        self.ambient.advance(dt)


@dataclass
class OperationalState:
    """Host-owned ops; not compactable chat. Minimal fixture interface."""

    request_ids: list[str] = field(default_factory=list)
    session_refs: list[str] = field(default_factory=list)
    pending: list[dict[str, str]] = field(default_factory=list)
    last_results: list[dict[str, Any]] = field(default_factory=list)

    def remember_id(self, *, request_id: str = "", session_ref: str = "") -> None:
        rid = (request_id or "").strip()
        ref = (session_ref or "").strip()
        if rid and rid not in self.request_ids:
            self.request_ids.append(rid)
        if ref and ref not in self.session_refs:
            self.session_refs.append(ref)

    def record_result(self, payload: dict[str, Any]) -> None:
        self.last_results.append(dict(payload))
        if len(self.last_results) > 16:
            self.last_results = self.last_results[-16:]

    def snapshot(self) -> dict[str, Any]:
        return {
            "request_ids": list(self.request_ids),
            "session_refs": list(self.session_refs),
            "pending": list(self.pending),
            "last_results": list(self.last_results[-4:]),
        }


@dataclass
class MemoryBundle:
    conversation: ConversationMemory = field(default_factory=ConversationMemory)
    ambient: AmbientMemory = field(default_factory=AmbientMemory)
    ops: OperationalState = field(default_factory=OperationalState)

    def temporal_adapter(self) -> TemporalBufferAdapter:
        return TemporalBufferAdapter(ambient=self.ambient)
