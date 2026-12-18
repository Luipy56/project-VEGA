"""Half-duplex self-listening protection (turn-scoped).

0.0.94 released the gate 400 ms after the TTS *queue* went idle. Apple Speech
often finalizes echo ~1 s after audio ends, so wake words in VEGA's own speech
leaked through after release.

0.0.95 keeps the gate open for the full assistant speaking turn (not per
queue-idle gap), then:

1. Records contaminated Apple ``session_id`` values seen while the gate is
   suppressing (speaking turn or the short resume delay).
2. Flushes recognition at turn end, then again when the gate releases, so a
   session that started during the protected window cannot finalize later.
3. Drops delayed callbacks whose ``session_id`` is still contaminated, even
   after the resume delay.

Sessions observed only after release stay usable. The resume delay stays
short. No text-similarity filter is used.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

from listen.logging_util import log_event

DEFAULT_RESUME_DELAY_MS = 400

EndTurnHook = Callable[[str], None]


class ListeningGate:
    """Transcription delivery gate driven by a TTS *speaking turn*."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._protection_enabled = True
        self._resume_delay_ms = DEFAULT_RESUME_DELAY_MS
        self._turn_open = False
        self._release_timer: threading.Timer | None = None
        self._generation = 0
        self._speaking_generation = 0
        self._conversation_id = ""
        self._interaction_id = ""
        self._activated_at: float | None = None
        self._drop_count = 0
        self._last_drop_log = 0.0
        self._blocked_sessions: set[int] = set()
        self._session_ceiling: int | None = None
        self._end_turn_hooks: list[EndTurnHook] = []
        self._release_hooks: list[EndTurnHook] = []
        self._timeline: list[dict[str, Any]] = []

    def configure(
        self,
        *,
        protection_enabled: bool | None = None,
        resume_delay_ms: int | float | None = None,
    ) -> None:
        with self._lock:
            if protection_enabled is not None:
                self._protection_enabled = bool(protection_enabled)
            if resume_delay_ms is not None:
                try:
                    delay = int(resume_delay_ms)
                except (TypeError, ValueError):
                    delay = DEFAULT_RESUME_DELAY_MS
                self._resume_delay_ms = max(0, min(5000, delay))

    def add_end_turn_hook(self, hook: EndTurnHook) -> None:
        with self._lock:
            if hook not in self._end_turn_hooks:
                self._end_turn_hooks.append(hook)

    def set_end_turn_hook(self, hook: EndTurnHook | None) -> None:
        """Replace hooks with a single listener (AlwaysListenManager)."""
        with self._lock:
            self._end_turn_hooks = [] if hook is None else [hook]

    def clear_end_turn_hooks(self) -> None:
        with self._lock:
            self._end_turn_hooks.clear()

    def add_release_hook(self, hook: EndTurnHook) -> None:
        with self._lock:
            if hook not in self._release_hooks:
                self._release_hooks.append(hook)

    def clear_release_hooks(self) -> None:
        with self._lock:
            self._release_hooks.clear()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "protection_enabled": self._protection_enabled,
                "resume_delay_ms": self._resume_delay_ms,
                "turn_open": self._turn_open,
                "active": self._turn_open,
                "suppressing": self._suppressing_unlocked(),
                "generation": self._generation,
                "speaking_generation": self._speaking_generation,
                "conversation_id": self._conversation_id,
                "interaction_id": self._interaction_id,
                "drop_count": self._drop_count,
                "release_pending": self._release_timer is not None,
                "session_ceiling": self._session_ceiling,
                "blocked_session_count": len(self._blocked_sessions),
            }

    def timeline_snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._timeline[-80:])

    def _mark(self, event: str, **fields: Any) -> None:
        row = {
            "t_mono": round(time.monotonic(), 4),
            "event": event,
            "generation": self._generation,
            "speaking_generation": self._speaking_generation,
            "turn_open": self._turn_open,
            **fields,
        }
        self._timeline.append(row)
        if len(self._timeline) > 200:
            self._timeline = self._timeline[-120:]

    def _suppressing_unlocked(self) -> bool:
        if not self._protection_enabled:
            return False
        return self._turn_open or self._release_timer is not None

    def is_suppressing(self) -> bool:
        with self._lock:
            return self._suppressing_unlocked()

    def _cancel_timer_unlocked(self) -> None:
        t = self._release_timer
        self._release_timer = None
        if t is not None:
            try:
                t.cancel()
            except Exception:
                pass

    def begin_turn(
        self,
        *,
        reason: str,
        conversation_id: str = "",
        interaction_id: str = "",
    ) -> bool:
        """Open (or keep) the speaking-turn gate. Idempotent within a turn."""
        with self._lock:
            if not self._protection_enabled:
                return False
            self._cancel_timer_unlocked()
            if conversation_id:
                self._conversation_id = conversation_id
            if interaction_id:
                self._interaction_id = interaction_id
            if not self._turn_open:
                self._turn_open = True
                self._generation += 1
                self._speaking_generation = self._generation
                self._activated_at = time.monotonic()
                self._drop_count = 0
                self._mark("listening_gate.activated", reason=reason)
                log_event(
                    "voice",
                    "listening_gate.activated",
                    level="INFO",
                    reason=reason,
                    generation=self._generation,
                    conversation_id=self._conversation_id or None,
                    interaction_id=self._interaction_id or None,
                )
            else:
                self._mark("listening_gate.turn_hold", reason=reason)
            return True

    # Back-compat name used by SpeechQueue 0.0.94 call sites.
    def activate(
        self,
        *,
        reason: str,
        conversation_id: str = "",
        interaction_id: str = "",
    ) -> bool:
        return self.begin_turn(
            reason=reason,
            conversation_id=conversation_id,
            interaction_id=interaction_id,
        )

    def note_playback_activity(self, *, reason: str = "chunk") -> None:
        """Fragment activity: cancel any premature release; keep turn open."""
        with self._lock:
            if not self._protection_enabled or not self._turn_open:
                return
            self._cancel_timer_unlocked()
            self._mark("listening_gate.chunk_hold", reason=reason)

    def note_queue_idle(self, *, reason: str = "queue_idle") -> None:
        """Queue drained but speaking turn may still be open — do *not* release."""
        with self._lock:
            if not self._turn_open:
                return
            self._cancel_timer_unlocked()
            self._mark("listening_gate.queue_idle_hold", reason=reason)
            log_event(
                "voice",
                "listening_gate.queue_idle_hold",
                level="DEBUG",
                reason=reason,
                generation=self._speaking_generation,
                conversation_id=self._conversation_id or None,
                interaction_id=self._interaction_id or None,
                rate_limit_s=1.0,
            )

    def note_recognition_session(self, session_id: Any) -> None:
        """Record Apple session ids observed while the gate is suppressing.

        Suppression covers the speaking turn and the short resume delay.
        A session that starts in that window is contaminated. Release then
        restarts recognition so the next session, which starts after the
        gate opens, remains usable. Sticky ceiling after a listener restart
        is still cleared on enable (0.0.111 Compact Mode).
        """
        try:
            sid = int(session_id)
        except (TypeError, ValueError):
            return
        with self._lock:
            if not self._protection_enabled:
                return
            if not self._suppressing_unlocked():
                return
            self._blocked_sessions.add(sid)
            if self._session_ceiling is None or sid > self._session_ceiling:
                self._session_ceiling = sid

    def end_turn(self, *, reason: str) -> None:
        """Close the speaking turn: flush hook, then schedule resume delay."""
        hooks: list[EndTurnHook] = []
        with self._lock:
            if not self._protection_enabled:
                return
            if not self._turn_open and self._release_timer is None:
                return
            self._cancel_timer_unlocked()
            # Turn is closing: stay suppressing until delay fires.
            self._turn_open = False
            self._mark("listening_gate.turn_ended", reason=reason)
            log_event(
                "voice",
                "listening_gate.turn_ended",
                level="INFO",
                reason=reason,
                generation=self._speaking_generation,
                session_ceiling=self._session_ceiling,
                blocked_session_count=len(self._blocked_sessions),
                conversation_id=self._conversation_id or None,
                interaction_id=self._interaction_id or None,
            )
            hooks = list(self._end_turn_hooks)
            delay_s = self._resume_delay_ms / 1000.0
            gen = self._speaking_generation

        for hook in hooks:
            try:
                hook(reason)
            except Exception:
                pass

        with self._lock:
            self._cancel_timer_unlocked()
            log_event(
                "voice",
                "listening_gate.release_scheduled",
                level="INFO",
                reason=reason,
                delay_ms=self._resume_delay_ms,
                generation=gen,
                conversation_id=self._conversation_id or None,
                interaction_id=self._interaction_id or None,
            )
            self._mark(
                "listening_gate.release_scheduled",
                reason=reason,
                delay_ms=self._resume_delay_ms,
            )

            def _fire() -> None:
                self._release(reason=f"delay:{reason}", expected_generation=gen)

            t = threading.Timer(delay_s, _fire)
            t.daemon = True
            self._release_timer = t
            t.start()

    def schedule_release(self, *, reason: str) -> None:
        """Deprecated 0.0.94 API — maps to end_turn (turn-scoped close)."""
        self.end_turn(reason=reason)

    def force_release(self, *, reason: str) -> None:
        """Immediate release (cancel / failure / new conversation / TTS off)."""
        hooks: list[EndTurnHook] = []
        with self._lock:
            self._cancel_timer_unlocked()
            if self._turn_open:
                self._turn_open = False
                hooks = list(self._end_turn_hooks)
        for hook in hooks:
            try:
                hook(reason)
            except Exception:
                pass
        self._release(reason=reason, expected_generation=None)

    def _clear_session_contamination_unlocked(self) -> None:
        self._blocked_sessions.clear()
        self._session_ceiling = None

    def clear_session_contamination(self, *, reason: str = "clear") -> None:
        """Drop sticky Apple session filters (listener restart / post-delay)."""
        with self._lock:
            had = bool(self._blocked_sessions) or self._session_ceiling is not None
            prev_ceiling = self._session_ceiling
            prev_blocked = len(self._blocked_sessions)
            self._clear_session_contamination_unlocked()
            if had:
                self._mark(
                    "listening_gate.session_contamination_cleared",
                    reason=reason,
                    prev_ceiling=prev_ceiling,
                    prev_blocked=prev_blocked,
                )
                log_event(
                    "voice",
                    "listening_gate.session_contamination_cleared",
                    level="INFO",
                    reason=reason,
                    prev_ceiling=prev_ceiling,
                    prev_blocked=prev_blocked,
                    generation=self._generation,
                )

    def _release(self, *, reason: str, expected_generation: int | None) -> None:
        hooks: list[EndTurnHook] = []
        with self._lock:
            if expected_generation is not None and expected_generation != self._speaking_generation:
                return
            # Restart recognition while still suppressing, before accept resumes.
            hooks = list(self._release_hooks)
        for hook in hooks:
            try:
                hook(reason)
            except Exception:
                pass
        with self._lock:
            if expected_generation is not None and expected_generation != self._speaking_generation:
                return
            was = self._turn_open or self._release_timer is not None
            self._cancel_timer_unlocked()
            self._turn_open = False
            # Keep session_ceiling / blocked_sessions after release so delayed
            # Apple finals from the speaking turn still drop (0.0.95). Listener
            # restart must call clear_session_contamination (0.0.111).
            if was or reason.startswith("delay:") or reason.startswith("tts_"):
                self._generation += 1
                self._mark(
                    "listening_gate.released",
                    reason=reason,
                    session_ceiling=self._session_ceiling,
                )
                log_event(
                    "voice",
                    "listening_gate.released",
                    level="INFO",
                    reason=reason,
                    generation=self._generation,
                    speaking_generation=self._speaking_generation,
                    drop_count=self._drop_count,
                    session_ceiling=self._session_ceiling,
                    blocked_session_count=len(self._blocked_sessions),
                    conversation_id=self._conversation_id or None,
                    interaction_id=self._interaction_id or None,
                )
            self._speaking_generation = self._generation

    def evaluate_transcription(self, *, session_id: Any = None) -> tuple[bool, str]:
        """Return (drop?, reason). reason is empty when accepting."""
        with self._lock:
            if not self._protection_enabled:
                return False, ""
            if self._turn_open:
                return True, "tts_playback"
            if self._release_timer is not None:
                return True, "tts_release_delay"
            sid: int | None
            try:
                sid = int(session_id) if session_id is not None else None
            except (TypeError, ValueError):
                sid = None
            if sid is not None:
                if sid in self._blocked_sessions:
                    return True, "contaminated_session"
                if self._session_ceiling is not None and sid <= self._session_ceiling:
                    return True, "session_ceiling"
            return False, ""

    def should_drop_transcription(self, *, session_id: Any = None) -> bool:
        drop, _reason = self.evaluate_transcription(session_id=session_id)
        return drop

    def record_drop(
        self,
        *,
        event_type: str,
        text_len: int = 0,
        reason: str = "gated",
        session_id: Any = None,
    ) -> None:
        with self._lock:
            # Expand contamination only while the gate is still suppressing.
            # Expanding after release poisoned restarted listeners (low sids).
            if self._suppressing_unlocked() and session_id is not None:
                try:
                    sid = int(session_id)
                    self._blocked_sessions.add(sid)
                    if self._session_ceiling is None or sid > self._session_ceiling:
                        self._session_ceiling = sid
                except (TypeError, ValueError):
                    pass
            self._drop_count += 1
            now = time.monotonic()
            if self._drop_count > 1 and (now - self._last_drop_log) < 0.5:
                return
            self._last_drop_log = now
            self._mark(
                "listening_gate.transcription_dropped",
                reason=reason,
                event_type=event_type,
                text_len=text_len,
                session_id=session_id,
                turn_open=self._turn_open,
                release_pending=self._release_timer is not None,
                session_ceiling=self._session_ceiling,
            )
            log_event(
                "voice",
                "listening_gate.transcription_dropped",
                level="INFO",
                reason=reason,
                event_type=event_type,
                text_len=text_len,
                session_id=session_id,
                generation=self._speaking_generation,
                drop_count=self._drop_count,
                turn_open=self._turn_open,
                release_pending=self._release_timer is not None,
                session_ceiling=self._session_ceiling,
                blocked_session_count=len(self._blocked_sessions),
                conversation_id=self._conversation_id or None,
                interaction_id=self._interaction_id or None,
                rate_limit_s=0.4,
            )

    def diagnostics(self) -> dict[str, Any]:
        """Safe mic/gate diagnostics (no audio samples)."""
        with self._lock:
            return {
                "protection_enabled": self._protection_enabled,
                "resume_delay_ms": self._resume_delay_ms,
                "turn_open": self._turn_open,
                "suppressing": self._suppressing_unlocked(),
                "release_pending": self._release_timer is not None,
                "generation": self._generation,
                "speaking_generation": self._speaking_generation,
                "drop_count": self._drop_count,
                "session_ceiling": self._session_ceiling,
                "blocked_session_count": len(self._blocked_sessions),
                "conversation_id": self._conversation_id,
                "interaction_id": self._interaction_id,
            }


_gate: ListeningGate | None = None
_gate_lock = threading.Lock()


def get_listening_gate() -> ListeningGate:
    global _gate
    with _gate_lock:
        if _gate is None:
            _gate = ListeningGate()
        return _gate


def reset_listening_gate_for_tests() -> ListeningGate:
    global _gate
    with _gate_lock:
        if _gate is not None:
            try:
                _gate.clear_end_turn_hooks()
                _gate.clear_release_hooks()
                _gate.force_release(reason="test_reset")
            except Exception:
                pass
        _gate = ListeningGate()
        return _gate


def configure_listening_gate_from_tts_config(prompt_config: dict[str, Any] | None) -> ListeningGate:
    gate = get_listening_gate()
    block: dict[str, Any] = {}
    if isinstance(prompt_config, dict) and isinstance(prompt_config.get("tts"), dict):
        block = prompt_config["tts"]
    protection = block.get("self_listening_protection", True)
    delay = block.get("listening_resume_delay_ms", DEFAULT_RESUME_DELAY_MS)
    gate.configure(protection_enabled=bool(protection), resume_delay_ms=delay)
    return gate
