"""Always Listening orchestration: native helper subprocess + wake gate."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from listen.apple_listener import AppleListenerProcess
from listen.wake import extract_command


@dataclass
class AlwaysListenSnapshot:
    enabled: bool
    phase: str
    locale: str
    last_text: str
    last_command: str | None
    listener_pid: int | None
    binary_ok: bool


class AlwaysListenManager:
    """Uses the Swift vega-listener subprocess only.

    Never runs AVAudioEngine / Speech inside the pywebview process — that
    combination freezes the Cocoa UI (beachball, unclosable window).
    """

    def __init__(
        self,
        *,
        locale: str = "en_US",
        silence_seconds: float = 1.0,
        cooldown_seconds: float = 1.25,
        min_chars: int = 2,
        on_command: Callable[[str], None] | None = None,
        on_state: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.locale = locale
        self.silence_seconds = silence_seconds
        self.cooldown_seconds = cooldown_seconds
        self.min_chars = min_chars
        self.on_command = on_command
        self.on_state = on_state
        self.enabled = False
        self.phase = "disabled"
        self.last_text = ""
        self.last_command: str | None = None
        self._last_fire = 0.0
        self._lock = threading.Lock()
        self._listener = AppleListenerProcess(
            locale=locale,
            silence_seconds=silence_seconds,
            on_event=self._on_event,
        )

    def snapshot(self) -> AlwaysListenSnapshot:
        return AlwaysListenSnapshot(
            enabled=self.enabled,
            phase=self.phase,
            locale=self.locale,
            last_text=self.last_text,
            last_command=self.last_command,
            listener_pid=self._listener.pid,
            binary_ok=self._listener.available,
        )

    def set_enabled(self, enabled: bool) -> AlwaysListenSnapshot:
        with self._lock:
            turning_on = enabled and not self.enabled
            turning_off = (not enabled) and self.enabled
            if turning_on:
                self.enabled = True
                self.phase = "starting"
            elif turning_off:
                self.enabled = False
                self.phase = "disabled"
        if turning_on:
            self._emit_state()
            try:
                self._listener.start()
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    self.enabled = False
                    self.phase = "error"
                    self.last_text = str(exc)
                self._emit_state()
                raise
        elif turning_off:
            self._listener.stop()
            self._emit_state()
        return self.snapshot()

    def shutdown(self) -> None:
        try:
            self.set_enabled(False)
        except Exception:
            pass
        try:
            self._listener.shutdown()
        except Exception:
            pass

    def _on_event(self, event: dict[str, Any]) -> None:
        et = str(event.get("type") or "")
        if et == "state":
            st = str(event.get("state") or "")
            if self.enabled and st == "listening":
                self.phase = "listening"
            elif st == "ready" and self.enabled:
                self.phase = "starting"
            elif st == "stopped" and not self.enabled:
                self.phase = "disabled"
            self._emit_state()
            return
        if et == "error":
            self.phase = "error"
            self.last_text = str(event.get("message") or "error")
            print(f"vega-listener error: {self.last_text}", file=__import__("sys").stderr)
            # Auto-disable so the UI switch can recover without a hard kill.
            self.enabled = False
            try:
                self._listener.stop()
            except Exception:
                pass
            self._emit_state()
            return
        if et == "debug":
            msg = str(event.get("message") or "")
            if msg:
                print(f"vega-listener: {msg}", file=__import__("sys").stderr)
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
                self._emit_state()
                return
            self._last_fire = now
            self.last_command = decision.command
            self.phase = "wake"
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
        # State is polled by the WebView via get_always_listen().
        # Do not push into WKWebView from listener threads (deadlocks Cocoa).
        if not self.on_state:
            return
        snap = self.snapshot()
        try:
            self.on_state(
                {
                    "enabled": snap.enabled,
                    "phase": snap.phase,
                    "locale": snap.locale,
                    "last_text": snap.last_text,
                    "last_command": snap.last_command,
                    "listener_pid": snap.listener_pid,
                    "binary_ok": snap.binary_ok,
                }
            )
        except Exception:
            pass
