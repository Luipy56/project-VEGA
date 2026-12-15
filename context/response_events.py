"""Lightweight response-event contract for streaming VEGA turns (RAM only)."""

from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

EventCallback = Callable[["ResponseEvent"], None]

KIND_TURN_STARTED = "turn.started"
KIND_ACK = "assistant.acknowledgement"
KIND_TEXT_DELTA = "assistant.text.delta"
KIND_TOOL_STARTED = "tool.started"
KIND_TOOL_COMPLETED = "tool.completed"
KIND_TOOL_FAILED = "tool.failed"
KIND_TURN_COMPLETED = "turn.completed"
KIND_TURN_CANCELLED = "turn.cancelled"
KIND_TURN_FAILED = "turn.failed"
KIND_SPEECH_CHUNK = "assistant.speech.chunk"


@dataclass
class ResponseEvent:
    kind: str
    conversation_id: str = ""
    turn_id: str = ""
    epoch: int = 0
    text: str = ""
    tool: str = ""
    request_id: str = ""
    state: str = ""
    ok: bool | None = None
    ts: float = field(default_factory=time.time)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


TOOL_PROGRESS_ACK = "I'll check that, sir."


def should_speak_acknowledgement(user_text: str, *, tool_seen: bool = False) -> bool:
    """Speak an ack only when a longer / tool-bound wait is likely."""
    if tool_seen:
        return True
    low = (user_text or "").casefold()
    wait_cues = (
        "investigate",
        "look into",
        "maestro",
        "what is happening with",
        "what's happening with",
        "whats happening with",
        "has that investigation",
        "has the investigation",
        "investigation finished",
        "request status",
        "maestro session",
        "check my mac",
        "temperature",
        "status of",
        "diagnose",
    )
    return any(cue in low for cue in wait_cues)


def cheap_acknowledgement(user_text: str, *, tool_seen: bool = False) -> str:
    """Deterministic English activity line. Empty means skip spoken ack.

    Progressive tool interventions (0.0.113): one generic phrase after a real
    tool start. Simple factual questions return "" so the answer is first audio.
    """
    if tool_seen:
        return TOOL_PROGRESS_ACK
    if not should_speak_acknowledgement(user_text, tool_seen=False):
        return ""
    # Pre-tool grace path kept for Maestro/wait cues only (no tool claim yet).
    low = (user_text or "").casefold()
    if any(
        cue in low
        for cue in (
            "investigate",
            "look into",
            "maestro",
            "what is happening with",
            "what's happening with",
            "whats happening with",
            "has that investigation",
            "has the investigation",
            "investigation finished",
            "request status",
            "maestro session",
        )
    ):
        return "I'll check that with Maestro."
    if "temperature" in low or "how hot" in low or "cpu" in low:
        return "Checking your Mac's status."
    if "diagnose" in low or "status of" in low or "check my mac" in low:
        return "I'll look into that."
    return "One moment."


@dataclass
class TurnStreamState:
    conversation_id: str = ""
    turn_id: str = ""
    epoch: int = 0
    active: bool = False
    phase: str = "thinking"
    ack: str = ""
    streamed_text: str = ""
    tool: str = ""
    tool_status: str = ""
    request_id: str = ""
    tool_state: str = ""
    ttft_ms: float | None = None
    display_text: str = ""
    spoken_text: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)

    def snapshot(self) -> dict[str, Any]:
        display = self.display_text or self.streamed_text
        return {
            "active": self.active,
            "phase": self.phase,
            "ack": self.ack,
            "streamed_text": self.streamed_text,
            "display_text": display,
            "spoken_text": self.spoken_text,
            "text": display or self.ack,
            "tool": self.tool,
            "tool_status": self.tool_status,
            "request_id": self.request_id,
            "tool_state": self.tool_state,
            "conversation_id": self.conversation_id,
            "turn_id": self.turn_id,
            "epoch": self.epoch,
            "ttft_ms": self.ttft_ms,
            "events": list(self.events[-24:]),
        }


_lock = threading.RLock()
_state = TurnStreamState()


def reset_stream_state() -> None:
    global _state
    with _lock:
        _state = TurnStreamState()


def get_stream_snapshot() -> dict[str, Any]:
    with _lock:
        return _state.snapshot()


def begin_stream(
    *,
    conversation_id: str,
    turn_id: str,
    epoch: int,
) -> TurnStreamState:
    global _state
    with _lock:
        _state = TurnStreamState(
            conversation_id=conversation_id,
            turn_id=turn_id,
            epoch=epoch,
            active=True,
            phase="thinking",
            started_at=time.time(),
        )
        return _state


def _live(epoch: int, conversation_id: str) -> bool:
    return (
        _state.active
        and _state.epoch == epoch
        and (
            not conversation_id
            or not _state.conversation_id
            or _state.conversation_id == conversation_id
        )
    )


def publish(event: ResponseEvent, *, on_event: EventCallback | None = None) -> bool:
    """Apply event to the RAM turn state. Return False when stale."""
    with _lock:
        if not _live(event.epoch, event.conversation_id):
            return False
        _state.events.append(event.as_dict())
        if len(_state.events) > 64:
            _state.events = _state.events[-64:]
        kind = event.kind
        if kind == KIND_TURN_STARTED:
            _state.phase = "thinking"
        elif kind == KIND_ACK:
            _state.ack = event.text
            if not _state.streamed_text:
                _state.phase = "acknowledging"
            if _state.ttft_ms is None and event.text:
                _state.ttft_ms = round((time.time() - _state.started_at) * 1000.0, 1)
        elif kind == KIND_TEXT_DELTA:
            if event.text:
                _state.streamed_text += event.text
                _state.display_text = _state.streamed_text
                _state.phase = "streaming"
                if _state.ttft_ms is None:
                    _state.ttft_ms = round(
                        (time.time() - _state.started_at) * 1000.0, 1
                    )
        elif kind == KIND_SPEECH_CHUNK:
            if event.text:
                if _state.spoken_text:
                    _state.spoken_text += " " + event.text
                else:
                    _state.spoken_text = event.text
        elif kind == KIND_TOOL_STARTED:
            _state.tool = event.tool
            _state.tool_status = "started"
            _state.phase = "tool"
        elif kind == KIND_TOOL_COMPLETED:
            _state.tool = event.tool or _state.tool
            _state.tool_status = "completed"
            _state.request_id = event.request_id or _state.request_id
            _state.tool_state = event.state
            _state.phase = "tool"
        elif kind == KIND_TOOL_FAILED:
            _state.tool = event.tool or _state.tool
            _state.tool_status = "failed"
            _state.phase = "tool"
        elif kind == KIND_TURN_COMPLETED:
            _state.phase = "finalizing"
            _state.active = False
            if event.text:
                # Accepted final answer owns display - do not keep a dirty stream
                # that may contain duplicated or thinking-tagged fragments.
                _state.streamed_text = event.text
                _state.display_text = event.text
        elif kind in {KIND_TURN_CANCELLED, KIND_TURN_FAILED}:
            _state.phase = "failed" if kind == KIND_TURN_FAILED else "cancelled"
            _state.active = False
    if on_event is not None:
        try:
            on_event(event)
        except Exception:
            pass
    return True


def end_stream(*, active: bool = False) -> None:
    with _lock:
        _state.active = active
