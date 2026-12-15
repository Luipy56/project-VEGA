"""Animated mascot visual-state mapping (offline-testable).

Pure conflict / priority rules for the header mascot. The JS renderer in
``ui_assets/mascot.js`` mirrors these priorities; this module is the unit-tested
source of truth for conflict behaviour.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# Base geometries (match docs/mascot-base-geometry-4-states.png).
STATE_IDLE = "idle"
STATE_LISTENING = "listening"
STATE_THINKING = "thinking"
STATE_SYNTHESIZING = "synthesizing"
STATE_SPEAKING = "speaking"

# Operational / variant states (derived geometries).
STATE_EXECUTING = "executing"
STATE_DELEGATING = "delegating"
STATE_SUCCESS = "success"
STATE_ERROR = "error"
STATE_MUTED = "muted"

# Priority: higher wins. Transients (success/error) sit above operational so a
# flash is visible; speaking is gated and never invented without a signal.
_PRIORITY: dict[str, int] = {
    STATE_ERROR: 100,
    STATE_SUCCESS: 90,
    STATE_SPEAKING: 80,
    STATE_SYNTHESIZING: 75,
    STATE_EXECUTING: 70,
    STATE_DELEGATING: 60,
    STATE_THINKING: 50,
    STATE_LISTENING: 40,
    STATE_MUTED: 20,
    STATE_IDLE: 10,
}

_ORCH_IN_PROGRESS = frozenset(
    {"thinking", "retrieving", "finalizing", "generating"}
)

# Always Listening phases that mean active capture / hearing (not idle armed).
_LISTEN_ACTIVE_PHASES = frozenset(
    {
        "capturing",
        "speech",
        "wake",
        "transcribing",
        "loading_model",
        "processing",
    }
)

_SPEECH_CAPTURE_PHASES = frozenset(
    {"recording", "loading_whisper", "transcribing"}
)


@dataclass(frozen=True)
class MascotSignals:
    """Read-only snapshot of app signals the mascot may consume."""

    focused: bool = True
    busy: bool = False
    execute_mode: bool = False
    speech_phase: str = "idle"
    always_enabled: bool = False
    always_phase: str = "disabled"
    wake_armed: bool = False
    extended_capturing: bool = False
    orch_phase: str | None = None
    response_phase: str | None = None
    response_source: str | None = None
    outcome_state: str | None = None
    executed: bool = False
    speaking_playback: bool = False
    tts_synthesizing: bool = False
    muted: bool = False
    force_state: str | None = None
    transient: str | None = None  # "success" | "error" | None


def _norm(value: str | None) -> str:
    return str(value or "").strip().lower()


def resolve_mascot_state(signals: MascotSignals | dict[str, Any]) -> str:
    """Return the winning visual state for the given signals.

    Developer ``force_state`` bypasses mapping (preview only). Production
    Speaking requires ``speaking_playback`` — never invent TTS.
    """
    if isinstance(signals, dict):
        signals = MascotSignals(
            focused=bool(signals.get("focused", True)),
            busy=bool(signals.get("busy", False)),
            execute_mode=bool(signals.get("execute_mode", False)),
            speech_phase=_norm(signals.get("speech_phase")) or "idle",
            always_enabled=bool(signals.get("always_enabled", False)),
            always_phase=_norm(signals.get("always_phase")) or "disabled",
            wake_armed=bool(signals.get("wake_armed", False)),
            extended_capturing=bool(signals.get("extended_capturing", False)),
            orch_phase=_norm(signals.get("orch_phase")) or None,
            response_phase=_norm(signals.get("response_phase")) or None,
            response_source=_norm(signals.get("response_source")) or None,
            outcome_state=_norm(signals.get("outcome_state")) or None,
            executed=bool(signals.get("executed", False)),
            speaking_playback=bool(signals.get("speaking_playback", False)),
            tts_synthesizing=bool(
                signals.get("tts_synthesizing", False)
                or signals.get("synthesizing", False)
            ),
            muted=bool(signals.get("muted", False)),
            force_state=_norm(signals.get("force_state")) or None,
            transient=_norm(signals.get("transient")) or None,
        )

    if signals.force_state:
        return signals.force_state

    candidates: list[str] = []

    transient = signals.transient
    if transient in {STATE_SUCCESS, STATE_ERROR}:
        candidates.append(transient)

    outcome = signals.outcome_state
    if outcome in {"error", "failed", "cancelled", "timeout"}:
        candidates.append(STATE_ERROR)
    elif outcome in {"completed", "success"} and signals.executed:
        candidates.append(STATE_SUCCESS)

    # Actual playback always outranks overlapping synthesis (prefetch of N+1).
    if signals.speaking_playback:
        candidates.append(STATE_SPEAKING)
    elif signals.tts_synthesizing:
        candidates.append(STATE_SYNTHESIZING)

    orch = signals.orch_phase or ""
    resp = signals.response_phase or ""
    in_orch = orch in _ORCH_IN_PROGRESS or resp in _ORCH_IN_PROGRESS

    source = signals.response_source or ""
    if signals.busy and source == "maestro":
        candidates.append(STATE_DELEGATING)
    elif resp in {"completed", "failed", "timeout"} and source == "maestro":
        # Brief post-handoff — still show delegating until idle settles.
        if signals.busy:
            candidates.append(STATE_DELEGATING)

    if signals.busy and signals.execute_mode and not in_orch:
        # Preview-only must never look like Executing.
        candidates.append(STATE_EXECUTING)

    if signals.busy or in_orch:
        candidates.append(STATE_THINKING)

    speech = signals.speech_phase
    always = signals.always_phase
    listening = (
        speech in _SPEECH_CAPTURE_PHASES
        or signals.extended_capturing
        or (
            signals.always_enabled
            and always in _LISTEN_ACTIVE_PHASES
        )
    )
    # wake_armed alone while phase is idle "listening" is not Listening geometry.
    if listening:
        candidates.append(STATE_LISTENING)

    if signals.muted and not candidates:
        candidates.append(STATE_MUTED)

    if not candidates:
        return STATE_IDLE

    return max(candidates, key=lambda s: _PRIORITY.get(s, 0))


def is_ambient_allowed(
    *,
    state: str,
    focused: bool,
    ambient_enabled: bool,
    reduced_motion: bool,
) -> bool:
    """Ambient idle gestures only when focused Idle and prefs allow."""
    if not ambient_enabled or reduced_motion:
        return False
    if not focused:
        return False
    return state == STATE_IDLE


def visual_brightness(
    *,
    state: str,
    focused: bool,
    reduced_motion: bool,
) -> float:
    """Relative brightness 0..1 for renderer modulation."""
    base = {
        STATE_IDLE: 0.82,
        STATE_MUTED: 0.38,
        STATE_LISTENING: 0.96,
        STATE_THINKING: 0.92,
        STATE_SYNTHESIZING: 0.95,
        STATE_SPEAKING: 0.98,
        STATE_EXECUTING: 1.0,
        STATE_DELEGATING: 0.88,
        STATE_SUCCESS: 1.0,
        STATE_ERROR: 0.95,
    }.get(state, 0.82)
    if not focused:
        base *= 0.45 if not reduced_motion else 0.35
    return max(0.12, min(1.0, base))
