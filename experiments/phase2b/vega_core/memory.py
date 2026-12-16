"""Three-way memory separation for VEGA Core (RAM only)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ConversationMemory:
    """Chronological cleaned user/assistant exchanges."""

    messages: list[dict[str, str]] = field(default_factory=list)

    def add_user(self, text: str) -> None:
        cleaned = (text or "").strip()
        if cleaned:
            self.messages.append({"role": "user", "content": cleaned})

    def add_assistant(self, *, speech: str | None, display: str | None) -> None:
        # Prefer speech; store display only when it differs and speech is absent
        content = speech if speech is not None else display
        if content is None or not str(content).strip():
            return
        self.messages.append({"role": "assistant", "content": str(content).strip()})

    def add_verified_result(self, summary: str) -> None:
        text = (summary or "").strip()
        if text:
            self.messages.append(
                {
                    "role": "assistant",
                    "content": f"[verified_operation_result]\n{text}",
                }
            )


@dataclass
class AmbientMemory:
    """Bounded untrusted ambient fragments (TemporalBuffer-shaped)."""

    fragments: list[tuple[float, str]] = field(default_factory=list)
    retention_s: float = 1800.0
    max_fragments: int = 50
    clock: float = 0.0
    enabled: bool = True

    def advance(self, dt: float = 1.0) -> None:
        self.clock += float(dt)
        self.expire()

    def append(self, text: str) -> None:
        if not self.enabled:
            return
        t = (text or "").strip()
        if not t:
            return
        # Dedupe exact consecutive repeats
        if self.fragments and self.fragments[-1][1] == t:
            return
        self.fragments.append((self.clock, t))
        if len(self.fragments) > self.max_fragments:
            self.fragments = self.fragments[-self.max_fragments :]
        self.expire()

    def expire(self) -> None:
        cut = self.clock - self.retention_s
        self.fragments = [(ts, s) for ts, s in self.fragments if ts >= cut]

    def clear(self) -> None:
        self.fragments.clear()

    def pack_recent(self, *, limit: int = 8, max_chars: int = 1200) -> str:
        if not self.enabled or not self.fragments:
            return ""
        parts: list[str] = []
        size = 0
        for _, s in reversed(self.fragments[-limit:]):
            if size + len(s) + 1 > max_chars:
                break
            parts.append(s)
            size += len(s) + 1
        parts.reverse()
        return "\n".join(parts)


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
