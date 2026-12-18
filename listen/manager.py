"""Always Listening orchestration: selectable Apple Speech or MLX Whisper+VAD."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from listen.active_request import ActiveRequestBuffer
from listen.apple_listener import AppleListenerProcess
from listen.config_io import (
    ALLOWED_ENGINES,
    ALLOWED_LOCALES,
    normalize_engine,
    normalize_locale,
    update_always_listen_toml,
)
from listen.extended_control import classify_control, is_start_remainder
from listen.logging_util import log_event
from listen.wake import extract_command
from listen.whisper_listener import WhisperAlwaysProcess

if TYPE_CHECKING:
    from context.buffer import TemporalBuffer

ROOT = Path(__file__).resolve().parents[1]

_FATAL_MARKERS = (
    "permission denied",
    "microphone permission",
    "speech recognition permission",
    "vega-listener missing",
    "not available for",
    "audio input format invalid",
    "unavailable. install",
)


@dataclass
class AlwaysListenSnapshot:
    enabled: bool
    phase: str
    locale: str
    on_device: bool
    engine: str
    last_text: str
    last_command: str | None
    listener_pid: int | None
    binary_ok: bool
    locales: dict[str, str]
    engines: dict[str, str]
    recovery_attempt: int = 0
    wake_armed: bool = False
    arm_seconds: float = 2.75
    extended_state: str = "idle"
    extended_text: str = ""
    extended_partial: str = ""
    extended_elapsed_s: float = 0.0
    extended_char_count: int = 0
    extended_error: str | None = None


class AlwaysListenManager:
    """Owns exactly one Always Listening engine at a time."""

    def __init__(
        self,
        *,
        locale: str = "es_ES",
        on_device: bool = False,
        engine: str = "apple",
        whisper_model: str = "mlx-community/whisper-large-v3-turbo",
        whisper_language: str = "auto",
        silence_seconds: float = 1.0,
        cooldown_seconds: float = 1.25,
        min_chars: int = 2,
        config_path: Path | None = None,
        on_command: Callable[[str], None] | None = None,
        on_state: Callable[[dict[str, Any]], None] | None = None,
        context_buffer: TemporalBuffer | None = None,
        extended_max_seconds: float = 180.0,
        extended_max_chars: int = 8000,
        extended_inactivity_seconds: float = 45.0,
    ) -> None:
        self.locale = normalize_locale(locale)
        self.on_device = bool(on_device)
        self.engine = normalize_engine(engine)
        self.whisper_model = whisper_model
        self.whisper_language = whisper_language
        self.silence_seconds = silence_seconds
        self.cooldown_seconds = cooldown_seconds
        self.min_chars = min_chars
        self.config_path = config_path or (ROOT / "config.toml")
        self.on_command = on_command
        self.on_state = on_state
        self._context_buffer = context_buffer
        self.enabled = False
        self.phase = "disabled"
        self.last_text = ""
        self.last_command: str | None = None
        self._last_fire = 0.0
        self._wake_armed_until = 0.0
        self.arm_seconds = 2.75
        self._lock = threading.Lock()
        self._recovery_attempt = 0
        self._max_recovery = 8
        self._recover_timer: threading.Timer | None = None
        self._extended_watch: threading.Timer | None = None
        self._stopping = False
        self._generation = 0
        self._extended = ActiveRequestBuffer(
            max_seconds=extended_max_seconds,
            max_chars=extended_max_chars,
            inactivity_seconds=extended_inactivity_seconds,
        )
        self._apple = AppleListenerProcess(
            locale=self.locale,
            silence_seconds=silence_seconds,
            on_device=self.on_device,
            on_event=self._on_event,
        )
        self._whisper = WhisperAlwaysProcess(
            model=self.whisper_model,
            language=self.whisper_language,
            end_silence_ms=silence_seconds * 1000.0,
            on_event=self._on_event,
        )
        try:
            from listen.listening_gate import get_listening_gate

            gate = get_listening_gate()
            gate.add_end_turn_hook(self._on_tts_speaking_turn_end)
            gate.add_release_hook(self._on_listening_gate_released)
        except Exception:
            pass

    def _active(self):
        return self._whisper if self.engine == "whisper" else self._apple

    def snapshot(self) -> AlwaysListenSnapshot:
        active = self._active()
        ext = self._extended.snapshot()
        phase = self.phase
        if ext.state == "capturing" and self.enabled:
            phase = "capturing"
        elif ext.state == "error" and self.enabled and phase not in {"processing", "wake"}:
            phase = "capturing"
        return AlwaysListenSnapshot(
            enabled=self.enabled,
            phase=phase,
            locale=self.locale,
            on_device=self.on_device,
            engine=self.engine,
            last_text=self.last_text,
            last_command=self.last_command,
            listener_pid=active.pid,
            binary_ok=active.available,
            locales=dict(ALLOWED_LOCALES),
            engines=dict(ALLOWED_ENGINES),
            recovery_attempt=self._recovery_attempt,
            wake_armed=self._wake_is_armed(),
            arm_seconds=self.arm_seconds,
            extended_state=ext.state,
            extended_text=ext.text,
            extended_partial=ext.partial,
            extended_elapsed_s=ext.elapsed_s,
            extended_char_count=ext.char_count,
            extended_error=ext.error,
        )

    def set_locale(self, locale: str) -> AlwaysListenSnapshot:
        loc = normalize_locale(locale)
        with self._lock:
            if loc == self.locale:
                return self.snapshot()
            self.locale = loc
        try:
            update_always_listen_toml(self.config_path, locale=loc)
        except Exception as exc:  # noqa: BLE001
            log_event("always", "config.persist_failed", level="WARNING", error=str(exc))
        self._apple = AppleListenerProcess(
            locale=self.locale,
            silence_seconds=self.silence_seconds,
            on_device=self.on_device,
            on_event=self._on_event,
        )
        if self.enabled and self.engine == "apple":
            self._restart_listener(reason="locale_changed")
        self._emit_state()
        return self.snapshot()

    def set_on_device(self, on_device: bool) -> AlwaysListenSnapshot:
        want = bool(on_device)
        with self._lock:
            if want == self.on_device:
                return self.snapshot()
            self.on_device = want
        try:
            update_always_listen_toml(self.config_path, on_device=want)
        except Exception as exc:  # noqa: BLE001
            log_event("always", "config.persist_failed", level="WARNING", error=str(exc))
        self._apple = AppleListenerProcess(
            locale=self.locale,
            silence_seconds=self.silence_seconds,
            on_device=self.on_device,
            on_event=self._on_event,
        )
        if self.enabled and self.engine == "apple":
            self._restart_listener(reason="on_device_changed")
        self._emit_state()
        return self.snapshot()

    def set_engine(self, engine: str) -> AlwaysListenSnapshot:
        eng = normalize_engine(engine)
        with self._lock:
            if eng == self.engine:
                return self.snapshot()
            was_enabled = self.enabled
            self.engine = eng
        try:
            update_always_listen_toml(self.config_path, engine=eng)
        except Exception as exc:  # noqa: BLE001
            log_event("always", "config.persist_failed", level="WARNING", error=str(exc))
        log_event("always", "listener.engine_changed", level="INFO", engine=eng)
        # Hard stop both to guarantee single mic owner.
        try:
            self._apple.stop()
        except Exception:
            pass
        try:
            self._whisper.stop()
        except Exception:
            pass
        if was_enabled:
            self.phase = "starting"
            self._emit_state()
            self._restart_listener(reason=f"engine:{eng}")
        else:
            self.phase = "disabled"
            self._emit_state()
        return self.snapshot()

    def _cancel_recovery(self) -> None:
        t = self._recover_timer
        self._recover_timer = None
        if t is not None:
            try:
                t.cancel()
            except Exception:
                pass

    def _restart_listener(self, *, reason: str) -> None:
        self._generation += 1
        gen = self._generation
        # Freeze/cancel extended capture so a restart cannot double-submit.
        self._cancel_extended(reason="listener_restart")
        log_event(
            "always",
            "listener.restart_requested",
            level="INFO",
            reason=reason,
            generation=gen,
            engine=self.engine,
            recovery_attempt=self._recovery_attempt,
        )
        for proc in (self._apple, self._whisper):
            try:
                proc.stop()
            except Exception:
                pass
        # Recreate wrappers with current settings.
        self._apple = AppleListenerProcess(
            locale=self.locale,
            silence_seconds=self.silence_seconds,
            on_device=self.on_device,
            on_event=self._on_event,
        )
        self._whisper = WhisperAlwaysProcess(
            model=self.whisper_model,
            language=self.whisper_language,
            end_silence_ms=self.silence_seconds * 1000.0,
            on_event=self._on_event,
        )
        self.phase = "starting"
        self._emit_state()
        if self.enabled and not self._stopping:
            try:
                self._active().start()
            except Exception as exc:  # noqa: BLE001
                self.phase = "error"
                self.last_text = str(exc)
                log_event(
                    "always",
                    "listener.start_failed",
                    level="ERROR",
                    error=str(exc),
                    engine=self.engine,
                    generation=gen,
                )
                self._schedule_recovery(reason=f"start_failed:{exc}")
                self._emit_state()

    def set_enabled(self, enabled: bool) -> AlwaysListenSnapshot:
        with self._lock:
            turning_on = enabled and not self.enabled
            turning_off = (not enabled) and self.enabled
            if turning_on:
                self.enabled = True
                self._stopping = False
                self.phase = "starting"
                self._recovery_attempt = 0
            elif turning_off:
                self.enabled = False
                self._stopping = True
                self.phase = "stopping"
        if turning_off:
            self._cancel_extended(reason="always_listen_off")
        if turning_on:
            self._cancel_recovery()
            try:
                from listen.listening_gate import get_listening_gate

                get_listening_gate().clear_session_contamination(
                    reason="listener_enable"
                )
            except Exception:
                pass
            log_event(
                "always",
                "listener.enable",
                level="INFO",
                locale=self.locale,
                engine=self.engine,
                on_device=self.on_device,
            )
            self._emit_state()
            try:
                # Ensure the other engine is fully stopped first.
                other = self._apple if self.engine == "whisper" else self._whisper
                other.stop()
                self._active().start()
            except Exception as exc:  # noqa: BLE001
                self.phase = "error"
                self.last_text = str(exc)
                log_event("always", "listener.start_failed", level="ERROR", error=str(exc), engine=self.engine)
                self._emit_state()
                if self._is_fatal(str(exc)):
                    raise
                self._schedule_recovery(reason=f"start_failed:{exc}")
        elif turning_off:
            self._cancel_recovery()
            log_event("always", "listener.disable", level="INFO", engine=self.engine)
            for proc in (self._apple, self._whisper):
                try:
                    proc.stop()
                except Exception:
                    pass
            self.phase = "disabled"
            self._emit_state()
        return self.snapshot()

    def shutdown(self) -> None:
        self._stopping = True
        self._cancel_recovery()
        self._cancel_extended_watch()
        self._cancel_extended(reason="shutdown")
        try:
            self.set_enabled(False)
        except Exception:
            pass
        for proc in (self._apple, self._whisper):
            try:
                proc.shutdown()
            except Exception:
                pass
        log_event("always", "listener.shutdown", level="INFO")

    def _is_fatal(self, message: str) -> bool:
        low = (message or "").lower()
        return any(m in low for m in _FATAL_MARKERS)

    def _is_recoverable_event(self, event: dict[str, Any]) -> bool:
        if event.get("recoverable") is True:
            return True
        if event.get("recoverable") is False:
            return False
        code = event.get("code")
        domain = str(event.get("domain") or "")
        msg = str(event.get("message") or "")
        if domain.endswith("LSRErrorDomain") and code in {201, 203, 216, 301}:
            return True
        if "kAFAssistantErrorDomain" in domain and code in {1101, 1107, 1110, 216}:
            return True
        if "recognition request was canceled" in msg.lower():
            return True
        if "transient" in msg.lower() or "whisper inference failed" in msg.lower():
            return True
        return not self._is_fatal(msg)

    def _schedule_recovery(self, *, reason: str) -> None:
        if not self.enabled or self._stopping:
            return
        self._cancel_recovery()
        self._recovery_attempt += 1
        attempt = self._recovery_attempt
        if attempt > self._max_recovery:
            self.phase = "error"
            self.last_text = f"Recovery exhausted after {self._max_recovery} attempts ({reason})"
            log_event(
                "always",
                "listener.recovery_exhausted",
                level="ERROR",
                reason=reason,
                recovery_attempt=attempt,
                engine=self.engine,
            )
            self._emit_state()
            return
        delay = min(8.0, 0.4 * (2 ** min(attempt - 1, 4)))
        self.phase = "recovering"
        log_event(
            "always",
            "listener.recovery_scheduled",
            level="WARNING",
            reason=reason,
            recovery_attempt=attempt,
            delay_s=delay,
            engine=self.engine,
        )
        self._emit_state()

        def _fire() -> None:
            if not self.enabled or self._stopping:
                return
            self._restart_listener(reason=f"recovery:{reason}")

        t = threading.Timer(delay, _fire)
        t.daemon = True
        self._recover_timer = t
        t.start()

    def _on_event(self, event: dict[str, Any]) -> None:
        et = str(event.get("type") or "")
        # Ignore events clearly tagged for the other engine while we are switched.
        eng = str(event.get("engine") or "")
        if eng == "whisper_vad" and self.engine != "whisper":
            return
        if eng in {"apple", "SFSpeechRecognizer"} and self.engine != "apple":
            return

        if et == "state":
            st = str(event.get("state") or "")
            if self.enabled and st in {"listening", "ready"}:
                if st == "listening":
                    self.phase = "listening"
                    if self._recovery_attempt:
                        log_event(
                            "always",
                            "listener.recovery_succeeded",
                            level="INFO",
                            recovery_attempt=self._recovery_attempt,
                            engine=self.engine,
                        )
                    self._recovery_attempt = 0
                elif st == "ready":
                    self.phase = "starting"
            elif st == "loading_model":
                self.phase = "loading_model"
            elif st == "transcribing":
                self.phase = "transcribing"
            elif st == "speech":
                self.phase = "speech"
            elif st == "stopped" and not self.enabled:
                self.phase = "disabled"
            self._emit_state()
            return
        if et in {"error", "recognition_failed"}:
            msg = str(event.get("message") or "error")
            self.last_text = msg
            recoverable = self._is_recoverable_event(event)
            log_event(
                "always",
                "listener.recognition_failed" if recoverable else "listener.fatal_error",
                level="WARNING" if recoverable else "ERROR",
                message=msg,
                domain=event.get("domain"),
                code=event.get("code"),
                recoverable=recoverable,
                intentional=bool(event.get("intentional")),
                session_id=event.get("session_id"),
                generation=self._generation,
                engine=self.engine,
            )
            if event.get("session_id") is not None:
                try:
                    from listen.listening_gate import get_listening_gate

                    get_listening_gate().note_recognition_session(event.get("session_id"))
                except Exception:
                    pass
            if not self.enabled or self._stopping:
                return
            if event.get("intentional"):
                return
            if recoverable:
                self.phase = "recovering"
                self._emit_state()
                if self._active().pid is None:
                    self._schedule_recovery(reason=msg)
                return
            self.phase = "error"
            self._emit_state()
            self._schedule_recovery(reason=msg)
            return
        if et in {"debug", "log"}:
            return
        if et in {"partial", "final", "endpoint"}:
            text = str(event.get("text") or "").strip()
            if not text:
                return
            # Half-duplex: while VEGA TTS is playing (or stale echo session),
            # drop transcriptions before wake / Extended / ambient / Maestro.
            if self._listening_gate_should_drop(et, text, event):
                return
            # Whisper emits finals only; Apple may emit partials for UI.
            self.last_text = text
            if et == "partial":
                if self._extended.is_capturing():
                    self._extended.set_partial(text)
                    self.phase = "capturing"
                else:
                    self.phase = "speech"
                self._emit_state()
                return
            if self._handle_extended_final(text):
                return
            decision = extract_command(text, min_chars=self.min_chars)
            armed = self._wake_is_armed()
            try:
                from listen.logging_util import log_conversation_event

                log_conversation_event(
                    "stt_final",
                    text,
                    source="voice",
                    engine=self.engine,
                )
            except Exception:
                pass
            log_event(
                "always",
                "wake.evaluated",
                level="DEBUG",
                reason=decision.reason,
                activated=decision.activated,
                armed=armed,
                engine=self.engine,
                text_len=len(text),
                rate_limit_s=0.5,
            )
            # Apple often finalizes "VEGA" alone, then the command in the next
            # recognition session after a silence restart. Arm briefly so the
            # follow-up final can auto-dispatch without pressing Run.
            if decision.reason in {"wake_only", "too_short"}:
                # Wake-only speech is not a direct command.
                self._record_context_final(text, source="ambient")
                self._arm_wake(reason=decision.reason, text_len=len(text))
                return
            if decision.activated and decision.command:
                try:
                    from listen.logging_util import log_conversation_event

                    log_conversation_event(
                        "wake",
                        decision.command,
                        source="voice",
                        engine=self.engine,
                        wake="VEGA",
                        command=decision.command,
                    )
                except Exception:
                    pass
                self._fire_command(decision.command, via="wake_in_utterance")
                return
            if armed and decision.reason == "no_wake":
                cmd = text.strip()
                if len(cmd) >= self.min_chars:
                    log_event(
                        "always",
                        "wake.follow_through",
                        level="INFO",
                        command_len=len(cmd),
                        engine=self.engine,
                    )
                    self._fire_command(cmd, via="armed_follow_through")
                    return
                self._clear_wake_arm()
            elif not armed and self._wake_armed_until:
                self._clear_wake_arm()
            # Non-wake finalized speech stays in ambient memory only.
            self._record_context_final(text, source="ambient")
            if not decision.activated:
                try:
                    from listen.logging_util import log_conversation_event

                    log_conversation_event(
                        "ambient",
                        text,
                        source="voice",
                        engine=self.engine,
                        wake_reason=decision.reason,
                    )
                except Exception:
                    pass
            self.phase = "listening"
            self._emit_state()

    def extended_finish(self) -> bool:
        """UI Send — submit assembled request once. Returns False if nothing to send."""
        return self._finish_extended(via="ui_send")

    def extended_cancel(self) -> bool:
        """UI Cancel — discard without Laya/Qwen/tools."""
        return self._cancel_extended(reason="ui_cancel")

    def _handle_extended_final(self, text: str) -> bool:
        """Process a final while idle (start) or capturing. True = consumed."""
        capturing = self._extended.is_capturing() or self._extended.state == "error"
        if capturing:
            # Limit surface before control so finish/cancel still work.
            self._check_extended_limits()
            decision = classify_control(text, capturing=True)
            if decision.kind == "cancel":
                self._cancel_extended(reason="voice_cancel")
                return True
            if decision.kind == "finish":
                if decision.content:
                    # Trailing finish may arrive after a limit error; still fold in.
                    self._extended.append_final(decision.content, allow_error=True)
                    log_event(
                        "always",
                        "extended.append",
                        level="INFO",
                        text_len=len(decision.content),
                        engine=self.engine,
                    )
                self._finish_extended(via="voice_finish")
                return True
            # Content fragment (or ignored duplicate start).
            if decision.kind == "none" and decision.reason != "start_while_capturing":
                if self._extended.state == "error":
                    # Accept finish/cancel only after a limit — do not keep growing.
                    self.phase = "capturing"
                    self._emit_state()
                    return True
                self._extended.append_final(text)
                log_event(
                    "always",
                    "extended.append",
                    level="INFO",
                    text_len=len(text),
                    engine=self.engine,
                )
                self.phase = "capturing"
                self._emit_state()
                self._check_extended_limits()
                return True
            self.phase = "capturing"
            self._emit_state()
            return True

        decision = classify_control(text, capturing=False)
        start_via = ""
        if decision.kind == "start":
            start_via = "phrase"
        elif self._wake_is_armed() and is_start_remainder(text):
            # Apple often splits "VEGA, escucha esto" → "VEGA" + "escucha esto".
            start_via = "armed_remainder"
        if start_via:
            self._clear_wake_arm()
            started = self._extended.start()
            if started:
                log_event(
                    "always",
                    "extended.start",
                    level="INFO",
                    engine=self.engine,
                    via=start_via,
                )
                self.phase = "capturing"
                self._schedule_extended_watch()
                self._emit_state()
            return True
        return False

    def _finish_extended(self, *, via: str) -> bool:
        assembled = self._extended.begin_submit()
        self._cancel_extended_watch()
        if assembled is None:
            # Empty cancel-like finish, or already submitted.
            if self._extended.state in {"cancelled", "idle"}:
                self._extended.reset_idle()
            self.phase = "listening" if self.enabled else "disabled"
            self._emit_state()
            return False
        log_event(
            "always",
            "extended.finish",
            level="INFO",
            text_len=len(assembled),
            engine=self.engine,
            via=via,
        )
        # Do not dump the active request into TemporalBuffer for this same turn.
        # Bypass short-command cooldown so a finish cannot drop the assembled ask.
        fired = self._fire_command(
            assembled, via=f"extended:{via}", bypass_cooldown=True
        )
        if fired:
            self._extended.mark_completed()
            self._extended.reset_idle()
            return True
        self._extended.mark_submit_error("fire_blocked")
        self.phase = "capturing"
        self._emit_state()
        return False

    def _cancel_extended(self, *, reason: str) -> bool:
        was = self._extended.cancel()
        self._cancel_extended_watch()
        if was:
            log_event(
                "always",
                "extended.cancel",
                level="INFO",
                reason=reason,
                engine=self.engine,
            )
        self._extended.reset_idle()
        if self.enabled and not self._stopping:
            self.phase = "listening"
        self._emit_state()
        return was

    def _check_extended_limits(self) -> None:
        reason = self._extended.check_limits()
        if not reason:
            return
        log_event(
            "always",
            "extended.limit",
            level="WARNING",
            reason=reason,
            engine=self.engine,
            text_len=self._extended.snapshot().char_count,
        )
        self.phase = "capturing"
        self._emit_state()

    def _cancel_extended_watch(self) -> None:
        t = self._extended_watch
        self._extended_watch = None
        if t is not None:
            try:
                t.cancel()
            except Exception:
                pass

    def _schedule_extended_watch(self) -> None:
        self._cancel_extended_watch()

        def _tick() -> None:
            if not self.enabled or self._stopping:
                return
            if not self._extended.is_active():
                return
            self._check_extended_limits()
            if self._extended.is_capturing():
                self._schedule_extended_watch()

        t = threading.Timer(1.0, _tick)
        t.daemon = True
        self._extended_watch = t
        t.start()

    def _listening_gate_should_drop(
        self, event_type: str, text: str, event: dict[str, Any] | None = None
    ) -> bool:
        """True when self-listening protection must discard this transcription."""
        try:
            from listen.listening_gate import get_listening_gate

            gate = get_listening_gate()
            session_id = None if not event else event.get("session_id")
            # Record sessions while the gate is suppressing, including the
            # short resume delay. The gate ignores ids observed after release.
            if session_id is not None:
                gate.note_recognition_session(session_id)
            drop, drop_reason = gate.evaluate_transcription(session_id=session_id)
            if not drop:
                return False
            gate.record_drop(
                event_type=event_type,
                text_len=len(text or ""),
                reason=drop_reason or "tts_playback",
                session_id=session_id,
            )
            # Stale wake arm from echo must not fire after release.
            self._clear_wake_arm()
            return True
        except Exception:
            return False

    def _flush_recognition(self, reason: str, *, event: str) -> None:
        self._clear_wake_arm()
        self._generation += 1
        flushed = False
        if self.enabled and not self._stopping and self.engine == "apple":
            try:
                flushed = bool(self._apple.restart_recognition())
            except Exception as exc:  # noqa: BLE001
                log_event(
                    "always",
                    "listening_gate.recognition_flush_failed",
                    level="WARNING",
                    reason=reason,
                    error=str(exc),
                    engine=self.engine,
                )
        log_event(
            "always",
            event,
            level="INFO",
            reason=reason,
            flushed=flushed,
            generation=self._generation,
            engine=self.engine,
        )

    def _on_tts_speaking_turn_end(self, reason: str) -> None:
        """Flush recognition at end of the complete TTS turn (not per fragment)."""
        self._flush_recognition(reason, event="listening_gate.recognition_flushed")

    def _on_listening_gate_released(self, reason: str) -> None:
        """Restart recognition when standby resumes, while the gate still drops."""
        self._flush_recognition(reason, event="listening_gate.recognition_released")

    def invalidate_recognition(self, *, reason: str = "invalidate") -> None:
        """Drop stale wake/Extended state after New Conversation or TTS recovery."""
        self._clear_wake_arm()
        self._generation += 1
        try:
            from listen.listening_gate import get_listening_gate

            get_listening_gate().force_release(reason=reason)
        except Exception:
            pass
        if self.enabled and not self._stopping and self.engine == "apple":
            try:
                self._apple.restart_recognition()
            except Exception:
                pass
        log_event(
            "always",
            "listening_gate.recognition_invalidated",
            level="INFO",
            reason=reason,
            generation=self._generation,
            engine=self.engine,
        )

    def _wake_is_armed(self) -> bool:
        return time.monotonic() < float(self._wake_armed_until or 0.0)

    def _arm_wake(self, *, reason: str, text_len: int) -> None:
        self._wake_armed_until = time.monotonic() + float(self.arm_seconds)
        self.phase = "wake"
        log_event(
            "always",
            "wake.armed",
            level="INFO",
            reason=reason,
            arm_seconds=self.arm_seconds,
            text_len=text_len,
            engine=self.engine,
        )
        self._emit_state()

    def _clear_wake_arm(self) -> None:
        self._wake_armed_until = 0.0

    def _fire_command(
        self, command: str, *, via: str, bypass_cooldown: bool = False
    ) -> bool:
        now = time.monotonic()
        if (
            not bypass_cooldown
            and now - self._last_fire < self.cooldown_seconds
        ):
            self.phase = "cooldown"
            self._emit_state()
            return False
        self._last_fire = now
        self._clear_wake_arm()
        self.last_command = command
        self.phase = "wake"
        log_event(
            "always",
            "wake.activated",
            level="INFO",
            command_len=len(command),
            engine=self.engine,
            via=via,
        )
        self._emit_state()
        if self.on_command:
            self.phase = "processing"
            self._emit_state()
            cmd = command

            def _run() -> None:
                try:
                    self.on_command(cmd)
                finally:
                    self.phase = "listening" if self.enabled else "disabled"
                    self._emit_state()

            threading.Thread(target=_run, name="vega-always-cmd", daemon=True).start()
        return True

    def _record_context_final(
        self,
        text: str,
        *,
        source: str = "ambient",
        utterance_id: str = "",
    ) -> None:
        """Append non-wake finalized speech to ambient memory.

        Direct wake commands and typed requests are not stored here.
        Partials never reach this helper. Dedupe lives in TemporalBuffer.
        """
        buf = self._context_buffer
        if buf is None:
            return
        try:
            import uuid

            buf.append(
                text,
                engine=self.engine,
                source=source or "ambient",
                utterance_id=utterance_id or uuid.uuid4().hex[:12],
            )
        except Exception as exc:  # noqa: BLE001
            log_event(
                "always",
                "context.append_failed",
                level="WARNING",
                error=str(exc),
                engine=self.engine,
                text_len=len(text),
            )

    def _emit_state(self) -> None:
        if not self.on_state:
            return
        snap = self.snapshot()
        try:
            self.on_state(
                {
                    "enabled": snap.enabled,
                    "phase": snap.phase,
                    "locale": snap.locale,
                    "on_device": snap.on_device,
                    "engine": snap.engine,
                    "last_text": snap.last_text,
                    "last_command": snap.last_command,
                    "listener_pid": snap.listener_pid,
                    "binary_ok": snap.binary_ok,
                    "locales": snap.locales,
                    "engines": snap.engines,
                    "recovery_attempt": snap.recovery_attempt,
                    "extended_state": snap.extended_state,
                    "extended_text": snap.extended_text,
                    "extended_partial": snap.extended_partial,
                    "extended_elapsed_s": snap.extended_elapsed_s,
                    "extended_char_count": snap.extended_char_count,
                    "extended_error": snap.extended_error,
                }
            )
        except Exception:
            pass
