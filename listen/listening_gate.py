"""Half-duplex self-listening protection for Always Listening.

While VEGA TTS is playing, transcription delivery is gated in Python before
wake-word / Extended / ambient-buffer / command routing. The Apple Speech
subprocess may keep running; this module does not stop or restart it.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from listen.logging_util import log_event

DEFAULT_RESUME_DELAY_MS = 400


class ListeningGate:
    """Transcription delivery gate driven by real TTS playback lifecycle."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._protection_enabled = True
        self._resume_delay_ms = DEFAULT_RESUME_DELAY_MS
        self._active = False
        self._release_timer: threading.Timer | None = None
        self._generation = 0
        self._speaking_generation = 0
        self._conversation_id = ""
        self._interaction_id = ""
        self._activated_at: float | None = None
        self._drop_count = 0
        self._last_drop_log = 0.0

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

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "protection_enabled": self._protection_enabled,
                "resume_delay_ms": self._resume_delay_ms,
                "active": self._active,
                "suppressing": self._suppressing_unlocked(),
                "generation": self._generation,
                "speaking_generation": self._speaking_generation,
                "conversation_id": self._conversation_id,
                "interaction_id": self._interaction_id,
                "drop_count": self._drop_count,
                "release_pending": self._release_timer is not None,
            }

    def _suppressing_unlocked(self) -> bool:
        if not self._protection_enabled:
            return False
        return self._active or self._release_timer is not None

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

    def activate(
        self,
        *,
        reason: str,
        conversation_id: str = "",
        interaction_id: str = "",
    ) -> bool:
        """Arm the gate before audio starts. Safe to call for adjacent chunks."""
        with self._lock:
            if not self._protection_enabled:
                return False
            self._cancel_timer_unlocked()
            already = self._active
            if conversation_id:
                self._conversation_id = conversation_id
            if interaction_id:
                self._interaction_id = interaction_id
            if not already:
                self._active = True
                self._generation += 1
                self._speaking_generation = self._generation
                self._activated_at = time.monotonic()
                self._drop_count = 0
                log_event(
                    "voice",
                    "listening_gate.activated",
                    level="INFO",
                    reason=reason,
                    generation=self._generation,
                    conversation_id=self._conversation_id or None,
                    interaction_id=self._interaction_id or None,
                )
            return True

    def note_playback_activity(self, *, reason: str = "chunk") -> None:
        """Keep the gate active across adjacent sentence fragments."""
        with self._lock:
            if not self._protection_enabled or not self._active:
                return
            self._cancel_timer_unlocked()
            del reason

    def schedule_release(self, *, reason: str) -> None:
        """After final audio, wait resume_delay_ms then release."""
        with self._lock:
            if not self._protection_enabled:
                return
            if not self._active and self._release_timer is None:
                return
            self._cancel_timer_unlocked()
            delay_s = self._resume_delay_ms / 1000.0
            gen = self._speaking_generation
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

            def _fire() -> None:
                self._release(reason=f"delay:{reason}", expected_generation=gen)

            t = threading.Timer(delay_s, _fire)
            t.daemon = True
            self._release_timer = t
            # Keep suppressing until timer fires (active may stay True).
            t.start()

    def force_release(self, *, reason: str) -> None:
        """Immediate release (cancel / failure / new conversation / TTS off)."""
        with self._lock:
            self._cancel_timer_unlocked()
        self._release(reason=reason, expected_generation=None)

    def _release(self, *, reason: str, expected_generation: int | None) -> None:
        with self._lock:
            if expected_generation is not None and expected_generation != self._speaking_generation:
                return
            was = self._active or self._release_timer is not None
            self._cancel_timer_unlocked()
            self._active = False
            if was:
                self._generation += 1
                log_event(
                    "voice",
                    "listening_gate.released",
                    level="INFO",
                    reason=reason,
                    generation=self._generation,
                    speaking_generation=self._speaking_generation,
                    drop_count=self._drop_count,
                    conversation_id=self._conversation_id or None,
                    interaction_id=self._interaction_id or None,
                )
            self._speaking_generation = self._generation

    def should_drop_transcription(self) -> bool:
        return self.is_suppressing()

    def record_drop(self, *, event_type: str, text_len: int = 0, reason: str = "gated") -> None:
        with self._lock:
            self._drop_count += 1
            now = time.monotonic()
            # Avoid per-fragment spam; log at most ~2/sec unless first drop.
            if self._drop_count > 1 and (now - self._last_drop_log) < 0.5:
                return
            self._last_drop_log = now
            log_event(
                "voice",
                "listening_gate.transcription_dropped",
                level="INFO",
                reason=reason,
                event_type=event_type,
                text_len=text_len,
                generation=self._speaking_generation,
                drop_count=self._drop_count,
                conversation_id=self._conversation_id or None,
                interaction_id=self._interaction_id or None,
                rate_limit_s=0.4,
            )


_gate: ListeningGate | None = None
_gate_lock = threading.Lock()


def get_listening_gate() -> ListeningGate:
    global _gate
    with _gate_lock:
        if _gate is None:
            _gate = ListeningGate()
        return _gate


def reset_listening_gate_for_tests() -> ListeningGate:
    """Replace the singleton (unit tests only)."""
    global _gate
    with _gate_lock:
        if _gate is not None:
            try:
                _gate.force_release(reason="test_reset")
            except Exception:
                pass
        _gate = ListeningGate()
        return _gate


def configure_listening_gate_from_tts_config(prompt_config: dict[str, Any] | None) -> ListeningGate:
    """Apply [tts] self-listening keys from raw config."""
    gate = get_listening_gate()
    block: dict[str, Any] = {}
    if isinstance(prompt_config, dict) and isinstance(prompt_config.get("tts"), dict):
        block = prompt_config["tts"]
    protection = block.get("self_listening_protection", True)
    delay = block.get("listening_resume_delay_ms", DEFAULT_RESUME_DELAY_MS)
    gate.configure(protection_enabled=bool(protection), resume_delay_ms=delay)
    return gate
