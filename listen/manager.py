"""Always Listening orchestration: native helper subprocess + wake gate."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from listen.apple_listener import AppleListenerProcess
from listen.config_io import ALLOWED_LOCALES, normalize_locale, update_always_listen_toml
from listen.logging_util import log_event
from listen.wake import extract_command

ROOT = Path(__file__).resolve().parents[1]

# Errors that require user action (permissions / missing binary). Do not auto-loop forever.
_FATAL_MARKERS = (
    "permission denied",
    "microphone permission",
    "speech recognition permission",
    "vega-listener missing",
    "not available for",
    "audio input format invalid",
)


@dataclass
class AlwaysListenSnapshot:
    enabled: bool
    phase: str
    locale: str
    on_device: bool
    last_text: str
    last_command: str | None
    listener_pid: int | None
    binary_ok: bool
    locales: dict[str, str]
    recovery_attempt: int = 0


class AlwaysListenManager:
    """Uses the Swift vega-listener subprocess only.

    Critical invariant: recoverable recognition errors must NOT flip the user's
    Always Listening preference to OFF.
    """

    def __init__(
        self,
        *,
        locale: str = "es_ES",
        on_device: bool = True,
        silence_seconds: float = 1.0,
        cooldown_seconds: float = 1.25,
        min_chars: int = 2,
        config_path: Path | None = None,
        on_command: Callable[[str], None] | None = None,
        on_state: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.locale = normalize_locale(locale)
        self.on_device = bool(on_device)
        self.silence_seconds = silence_seconds
        self.cooldown_seconds = cooldown_seconds
        self.min_chars = min_chars
        self.config_path = config_path or (ROOT / "config.toml")
        self.on_command = on_command
        self.on_state = on_state
        self.enabled = False
        self.phase = "disabled"
        self.last_text = ""
        self.last_command: str | None = None
        self._last_fire = 0.0
        self._lock = threading.Lock()
        self._recovery_attempt = 0
        self._max_recovery = 8
        self._recover_timer: threading.Timer | None = None
        self._stopping = False
        self._generation = 0
        self._listener = self._make_listener()

    def _make_listener(self) -> AppleListenerProcess:
        return AppleListenerProcess(
            locale=self.locale,
            silence_seconds=self.silence_seconds,
            on_device=self.on_device,
            on_event=self._on_event,
        )

    def snapshot(self) -> AlwaysListenSnapshot:
        return AlwaysListenSnapshot(
            enabled=self.enabled,
            phase=self.phase,
            locale=self.locale,
            on_device=self.on_device,
            last_text=self.last_text,
            last_command=self.last_command,
            listener_pid=self._listener.pid,
            binary_ok=self._listener.available,
            locales=dict(ALLOWED_LOCALES),
            recovery_attempt=self._recovery_attempt,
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
        if self.enabled:
            self._restart_listener(reason="locale_changed")
        else:
            self._listener = self._make_listener()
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
        if self.enabled:
            self._restart_listener(reason="on_device_changed")
        else:
            self._listener = self._make_listener()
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
        log_event(
            "always",
            "listener.restart_requested",
            level="INFO",
            reason=reason,
            generation=gen,
            recovery_attempt=self._recovery_attempt,
        )
        try:
            self._listener.stop()
        except Exception as exc:  # noqa: BLE001
            log_event("always", "listener.stop_failed", level="WARNING", error=str(exc), generation=gen)
        self._listener = self._make_listener()
        self.phase = "starting"
        self._emit_state()
        if self.enabled and not self._stopping:
            try:
                self._listener.start()
            except Exception as exc:  # noqa: BLE001
                self.phase = "error"
                self.last_text = str(exc)
                log_event("always", "listener.start_failed", level="ERROR", error=str(exc), generation=gen)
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
        if turning_on:
            self._cancel_recovery()
            self._listener = self._make_listener()
            log_event("always", "listener.enable", level="INFO", locale=self.locale, on_device=self.on_device)
            self._emit_state()
            try:
                self._listener.start()
            except Exception as exc:  # noqa: BLE001
                self.phase = "error"
                self.last_text = str(exc)
                # Keep enabled=True so UI preference stays on; surface error + recovery.
                log_event("always", "listener.start_failed", level="ERROR", error=str(exc))
                self._emit_state()
                if self._is_fatal(str(exc)):
                    raise
                self._schedule_recovery(reason=f"start_failed:{exc}")
        elif turning_off:
            self._cancel_recovery()
            log_event("always", "listener.disable", level="INFO")
            self._listener.stop()
            self.phase = "disabled"
            self._emit_state()
        return self.snapshot()

    def shutdown(self) -> None:
        self._stopping = True
        self._cancel_recovery()
        try:
            self.set_enabled(False)
        except Exception:
            pass
        try:
            self._listener.shutdown()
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
        if "transient" in msg.lower():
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
        )
        self._emit_state()

        def _fire() -> None:
            if not self.enabled or self._stopping:
                return
            log_event(
                "always",
                "listener.recovery_attempt",
                level="INFO",
                reason=reason,
                recovery_attempt=attempt,
            )
            self._restart_listener(reason=f"recovery:{reason}")

        t = threading.Timer(delay, _fire)
        t.daemon = True
        self._recover_timer = t
        t.start()

    def _on_event(self, event: dict[str, Any]) -> None:
        et = str(event.get("type") or "")
        if et == "state":
            st = str(event.get("state") or "")
            if self.enabled and st == "listening":
                self.phase = "listening"
                if self._recovery_attempt:
                    log_event(
                        "always",
                        "listener.recovery_succeeded",
                        level="INFO",
                        recovery_attempt=self._recovery_attempt,
                    )
                self._recovery_attempt = 0
            elif st == "ready" and self.enabled:
                self.phase = "starting"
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
            )
            if not self.enabled or self._stopping:
                return
            if event.get("intentional"):
                # Cancel during our own restart — ignore.
                return
            if recoverable:
                self.phase = "recovering"
                self._emit_state()
                # Prefer in-process Swift restart; if helper died, recover here.
                if self._listener.pid is None:
                    self._schedule_recovery(reason=msg)
                return
            # Fatal: keep preference ON, expose error, bounded recovery.
            self.phase = "error"
            self._emit_state()
            self._schedule_recovery(reason=msg)
            return
        if et in {"debug", "log"}:
            # Structured helper diagnostics already persisted by apple_listener.
            return
        if et in {"partial", "final", "endpoint"}:
            text = str(event.get("text") or "").strip()
            if not text:
                return
            self.last_text = text
            if et == "partial":
                self.phase = "speech"
                self._emit_state()
                return
            decision = extract_command(text, min_chars=self.min_chars)
            if not decision.activated or not decision.command:
                self.phase = "listening"
                self._emit_state()
                return
            now = time.monotonic()
            if now - self._last_fire < self.cooldown_seconds:
                self.phase = "cooldown"
                log_event(
                    "always",
                    "wake.suppressed_cooldown",
                    level="DEBUG",
                    rate_limit_s=1.0,
                )
                self._emit_state()
                return
            self._last_fire = now
            self.last_command = decision.command
            self.phase = "wake"
            log_event("always", "wake.activated", level="INFO", command_len=len(decision.command))
            self._emit_state()
            if self.on_command:
                self.phase = "processing"
                self._emit_state()
                cmd = decision.command

                def _run() -> None:
                    try:
                        self.on_command(cmd)
                    finally:
                        self.phase = "listening" if self.enabled else "disabled"
                        self._emit_state()

                threading.Thread(target=_run, name="vega-always-cmd", daemon=True).start()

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
                    "last_text": snap.last_text,
                    "last_command": snap.last_command,
                    "listener_pid": snap.listener_pid,
                    "binary_ok": snap.binary_ok,
                    "locales": snap.locales,
                    "recovery_attempt": snap.recovery_attempt,
                }
            )
        except Exception:
            pass
