"""Native macOS liquid-glass UI for project-VEGA (pywebview + WKWebView).

Uses system vibrancy (NSVisualEffectView) for real backdrop blur. HTML/CSS
provides frosted panels and edge lighting inspired by raro42/mac-stats (MIT).
CommandService / Ollaya / tools stay in Python. Optional MLX Whisper runs only
in an isolated short-lived subprocess via SpeechManager.
"""

from __future__ import annotations

import atexit
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

from main import CommandService
from version import __version__, format_version
from context.message_queue import MessageQueue, wait_associated_speech
from speech.manager import MODE_DICTATION, MODE_WHISPER, SpeechManager, speech_deps_status
from listen.wake import extract_command
from context.router import CONTEXT_INTENT, is_context_query
from listen.manager import AlwaysListenManager
from response_panel import (
    SOURCE_QWEN,
    build_orch_diagnostics,
    build_response_panel,
    map_orch_phase,
    placeholder_for_phase,
)
from context import (
    ContextConfig,
    TemporalBuffer,
    VemaConfig,
    clear_orchestration_conversation,
    minutes_to_seconds,
    seconds_to_minutes,
    update_context_toml,
    update_tts_toml,
    update_ui_toml,
    update_vema_toml,
    update_generative_model_toml,
)
from ui_presentation import (
    COMPANION_HEIGHT,
    COMPANION_MIN_SIZE,
    COMPANION_WIDTH,
    INTERACTION_MIN_SIZE,
    MODE_COLLAPSING,
    MODE_COMPANION,
    MODE_EXPANDING,
    MODE_INTERACTION,
    clamp_topleft_frame,
    companion_frame_from_interaction,
    next_presentation_state,
    normalize_mode,
    prefs_from_ui_mapping,
    transition_duration_ms,
)
from context.agent_local_orchestrate import clear_agent_local_conversation
from context.pydantic_ai_backend import (
    active_pydantic_conversation_id,
    reset_pydantic_ai_session,
)
from context.vega_core_backend import reset_vega_core_session

ASSETS = Path(__file__).resolve().parent / "ui_assets"
INDEX = ASSETS / "index.html"
ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.toml"

_INTENT_LABELS = {
    "chrome_open": "Open Chrome",
    "chrome_new_window": "New Chrome window",
    "terminal_open": "Open Terminal",
    "terminal_new_window": "New Terminal window",
    "finder_open": "Open Finder",
    "volume_up": "Volume up",
    "volume_down": "Volume down",
    "volume_mute": "Mute volume",
    "context_reminder": "Context reminder",
    "llm": "LLM answer",
    "llm_general": "LLM answer",  # legacy alias (pre-2501)
    "vema_task": "Maestro task",
}



# Stable AppKit/PyObjC classes (never define nested NSObject subclasses in a loop).
_VegaMenuTargetCls = None
_VegaMainInstallerCls = None


def _vega_menu_target_class():
    """NSObject target that looks up callbacks by representedObject index.

    PyObjC often drops arbitrary Python attrs on NSObject instances, so we keep
    callables in a retained list and pass the index via NSNumber.
    """
    global _VegaMenuTargetCls
    if _VegaMenuTargetCls is not None:
        return _VegaMenuTargetCls
    from Foundation import NSObject

    class VegaMenuTarget(NSObject):
        def act_(self, sender):  # noqa: N802
            try:
                obj = sender.representedObject()
                idx = int(obj.integerValue()) if hasattr(obj, "integerValue") else int(obj)
            except Exception:
                return
            cbs = getattr(VegaMenuTarget, "_callbacks", None)
            if not cbs or idx < 0 or idx >= len(cbs):
                return
            cb = cbs[idx]
            if cb is not None:
                cb(sender)

    VegaMenuTarget._callbacks = []
    _VegaMenuTargetCls = VegaMenuTarget
    return _VegaMenuTargetCls


def _vega_main_installer_class():
    global _VegaMainInstallerCls
    if _VegaMainInstallerCls is not None:
        return _VegaMainInstallerCls
    from Foundation import NSObject

    class VegaMainInstaller(NSObject):
        def run_(self, _sender):  # noqa: N802
            cbs = getattr(VegaMainInstaller, "_callbacks", {})
            cb = cbs.get(id(self))
            if cb is not None:
                cb()

    VegaMainInstaller._callbacks = {}
    _VegaMainInstallerCls = VegaMainInstaller
    return _VegaMainInstallerCls



def _run_on_main_sync(fn, *, timeout: float = 5.0):
    """Run ``fn`` on the Cocoa main thread; AppKit forbids window mutations elsewhere.

    pywebview exposes API methods on a worker thread. Companion chrome / setFrame
    must hop to main or AppKit traps with "Must only be used from the main thread"
    (NSWindow shadow / frame updates).
    """
    from Foundation import NSThread
    from PyObjCTools import AppHelper

    if NSThread.isMainThread():
        return fn()

    box: dict[str, Any] = {}
    done = threading.Event()

    def _wrap() -> None:
        try:
            box["value"] = fn()
        except Exception as exc:  # noqa: BLE001
            box["error"] = exc
        finally:
            done.set()

    AppHelper.callAfter(_wrap)
    if not done.wait(timeout):
        raise TimeoutError("timed out waiting for Cocoa main thread")
    if "error" in box:
        raise box["error"]
    return box.get("value")

class VegaApi:
    """Methods exposed to the WebKit page via pywebview.api."""

    def __init__(
        self,
        service: CommandService,
        speech: SpeechManager,
        always: AlwaysListenManager,
        window_holder: dict[str, Any],
        context_buffer: TemporalBuffer | None = None,
        config_path: Path | None = None,
    ) -> None:
        self.service = service
        self.speech = speech
        self.always = always
        self._window_holder = window_holder
        self._config_path = config_path or CONFIG_PATH
        ctx_raw = service.config.raw.get("context", {}) or {}
        # TemporalBuffer defines __len__; empty buffers are falsy — do not use `or`.
        self.context = (
            context_buffer
            if context_buffer is not None
            else TemporalBuffer(ContextConfig.from_mapping(ctx_raw))
        )
        self._execute_pref = False
        self._active_handle = None
        self._lock = threading.Lock()
        self._compact_height = int(service.config.ui.get("window_height", 580))
        self._details_height = int(service.config.ui.get("window_height_details", 700))
        self._width = int(service.config.ui.get("window_width", 480))
        self._presentation_mode = normalize_mode(
            service.config.ui.get("presentation_mode", MODE_INTERACTION)
        )
        self._presentation_lock = threading.Lock()
        self._companion_menu_target = None
        self._mq_outcome_holder: dict[str, Any] = {"seq": 0, "outcome": None}
        self._mq = MessageQueue(
            turn_runner=self._mq_run_turn,
            speech_waiter=self._mq_wait_speech,
            cancel_hooks=self._mq_cancel_hooks,
            max_pending=8,
            on_outcome=self._mq_on_outcome,
        )

    def bootstrap(self) -> dict[str, Any]:
        ok, msg = self.service.client.reachable()
        mok, mmsg = self.service.client.model_available()
        deps = speech_deps_status()
        snap = self.speech.snapshot()
        ctx = self.get_context_settings()
        return {
            "ollaya_ok": ok,
            "model_ok": mok,
            "ollaya_label": f"{'reachable' if ok else 'unreachable'} — {msg[:80]}",
            "model_label": f"{'available' if mok else 'missing'} — {mmsg}",
            "model": self.service.client.model,
            "generative_model": __import__(
                "context.generative_model", fromlist=["resolve_generative_model"]
            ).resolve_generative_model(self.service.config.raw),
            "threshold": self.service.client.acceptance_threshold,
            "base_url": self.service.client.base_url,
            "speech_mode": snap.mode,
            "speech_phase": snap.phase,
            "whisper_ready": snap.whisper_ready,
            "whisper_deps": deps,
            "whisper_model": self.speech.model,
            "worker_pid": snap.worker_pid,
            "version": __version__,
            "version_label": format_version(),
            "always_listen_enabled": self.always.enabled,
            "always_listen_phase": self.always.phase,
            "always_listen_locale": self.always.locale,
            "always_listen_on_device": self.always.on_device,
            "always_listen_engine": self.always.engine,
            "always_listen_locales": self.always.snapshot().locales,
            "always_listen_engines": self.always.snapshot().engines,
            "always_listen_binary_ok": self.always.snapshot().binary_ok,
            "context_enabled": ctx["enabled"],
            "context_retention_minutes": ctx["retention_minutes"],
            "context_fragment_count": ctx["fragment_count"],
            **{f"vema_{k}": v for k, v in self.get_vema_settings().items()},
            **{f"tts_{k}": v for k, v in self.get_tts_settings().items()},
            "presentation": self.get_presentation(),
            "core_diag": (os.environ.get("VEGA_CORE_DIAG") or "").strip().casefold()
            in {"1", "true", "yes", "on"},
            "core_diag_run_id": (os.environ.get("VEGA_RUN_ID") or "").strip(),
        }

    def get_speech_status(self) -> dict[str, Any]:
        snap = self.speech.snapshot()
        deps = speech_deps_status()
        return {
            **snap.__dict__,
            "whisper_deps": deps,
            "worker_running": self.speech.worker_running(),
        }

    def set_speech_mode(self, mode: str) -> dict[str, Any]:
        # Mode changes must not load Whisper — SpeechManager enforces that.
        return self.speech.set_mode(mode)

    def speech_toggle_record(self) -> dict[str, Any]:
        # May block while the isolated worker runs; pywebview executes API
        # methods on a worker thread so the UI can keep polling status.
        return self.speech.toggle_record()

    def speech_cancel(self) -> dict[str, Any]:
        return self.speech.cancel()

    def new_conversation(self) -> dict[str, Any]:
        # Fresh RAM conversation. Does not stop listen or clear the voice buffer.
        try:
            from context.response_events import reset_stream_state

            reset_stream_state()
        except Exception:
            pass
        try:
            self.always.invalidate_recognition(reason="new_conversation")
        except Exception:
            pass
        reset_pydantic_ai_session(reason="operator")
        try:
            reset_vega_core_session(reason="operator")
        except Exception:
            pass
        try:
            clear_agent_local_conversation()
        except Exception:
            pass
        clear_orchestration_conversation()
        return {
            "ok": True,
            "conversation_id": active_pydantic_conversation_id(),
        }

    def submit(self, text: str, execute: bool) -> dict[str, Any]:
        """Enqueue a typed turn on the Message Queue (never preempts)."""
        self._execute_pref = bool(execute)
        text = (text or "").strip()
        if not text:
            return {
                "state": "Rejected",
                "transcript": "",
                "intent": None,
                "model_score": None,
                "result_text": "Empty input",
                "decide_ms": 0.0,
                "tool_ms": 0.0,
                "details_json": "-",
                "queued": False,
                "ok": False,
            }

        from listen.logging_util import log_event

        # Manual Run: wake optional. Strip VEGA/JARVIS when present; otherwise
        # route the full line (LLM-first). Always Listening still requires wake
        # before it calls process_text.
        wake = extract_command(text)
        if wake.reason in {"wake_only", "too_short", "empty"}:
            reason = {
                "wake_only": "Wake word only - add a command after VEGA or JARVIS.",
                "too_short": "Command after the wake word is too short.",
                "empty": "Empty input",
            }.get(wake.reason, "Wake word only - add a command.")
            log_event(
                "ui",
                "submit.rejected_wake",
                level="INFO",
                wake_reason=wake.reason,
                text_len=len(text),
                result=reason,
                context_enabled=bool(
                    self.context is not None and self.context.config.enabled
                ),
            )
            return {
                "state": "Rejected",
                "transcript": text,
                "intent": None,
                "model_score": None,
                "result_text": reason,
                "decide_ms": 0.0,
                "tool_ms": 0.0,
                "details_json": "-",
                "response_phase": "idle",
                "response_source": "none",
                "response_text": "",
                "response_label": "",
                "response_show_answer": False,
                "route": "unknown",
                "route_reason": wake.reason,
                "queued": False,
                "ok": False,
            }

        command = wake.command if wake.activated and wake.command else text
        enq = self._mq.enqueue(
            command,
            execute_allowed=bool(execute),
            source="user",
            kind="command",
            meta={"raw_transcript": text},
        )
        log_event(
            "ui",
            "submit.enqueued" if enq.get("ok") else "submit.enqueue_rejected",
            level="INFO" if enq.get("ok") else "WARNING",
            command_len=len(command),
            request_id=enq.get("request_id"),
            started=bool(enq.get("started")),
            code=enq.get("code"),
            pending=(enq.get("snapshot") or {}).get("pending_count"),
        )
        if not enq.get("ok"):
            return {
                "state": "Rejected",
                "transcript": text,
                "intent": None,
                "model_score": None,
                "result_text": str(enq.get("error") or "Queue rejected"),
                "decide_ms": 0.0,
                "tool_ms": 0.0,
                "details_json": "-",
                "response_phase": "idle",
                "response_source": "none",
                "response_text": str(enq.get("error") or ""),
                "response_label": "",
                "response_show_answer": True,
                "queued": False,
                "ok": False,
                "mq": enq.get("snapshot"),
                "code": enq.get("code"),
            }
        started = bool(enq.get("started"))
        return {
            "state": "Started" if started else "Queued",
            "transcript": text,
            "intent": None,
            "model_score": None,
            "result_text": "Started" if started else "Queued",
            "decide_ms": 0.0,
            "tool_ms": 0.0,
            "details_json": "-",
            "request_id": enq.get("request_id"),
            "response_phase": "thinking" if started else "idle",
            "response_source": "none",
            "response_text": "",
            "response_label": "",
            "response_show_answer": False,
            "queued": True,
            "started": started,
            "ok": True,
            "mq": enq.get("snapshot"),
            "execute_allowed": bool(execute),
        }

    def _mq_run_turn(self, item: Any) -> dict[str, Any]:
        """Execute one queued turn via CommandService (Preview/Execute frozen)."""
        from listen.logging_util import log_event

        execute = bool(getattr(item, "execute_allowed", False))
        command = str(getattr(item, "text", "") or "")
        try:
            from listen.logging_util import log_conversation_event

            kind = str(getattr(item, "kind", "") or "")
            if kind != "voice_command":
                log_conversation_event("typed", command, source="typed")
        except Exception:
            pass
        with self._lock:
            self._ui_execute_checked = bool(execute)
            handle = self.service.begin_request(execute_allowed=execute)
            if handle is None:
                try:
                    self.service.cancel()
                except Exception:
                    pass
                stuck = self._active_handle
                if stuck is not None:
                    self.service.clear_active(stuck)
                    self._active_handle = None
                handle = self.service.begin_request(execute_allowed=execute)
            if handle is None:
                return {
                    "state": "Error",
                    "transcript": command,
                    "result_text": "Another request is active",
                    "response_phase": "failed",
                    "response_show_answer": True,
                    "request_id": getattr(item, "request_id", None),
                }
            self._active_handle = handle
        try:
            log_event(
                "ui",
                "interaction.started",
                level="INFO",
                interaction_id=getattr(handle, "interaction_id", None) or None,
                request_id=handle.request_id,
                mq_request_id=getattr(item, "request_id", None),
                source=str(getattr(item, "source", "user") or "user"),
                command_len=len(command),
                execute_allowed=execute,
            )
            outcome = self.service.process_text(
                command,
                handle,
                execute_now=lambda: bool(execute),
            )
            # Direct typed and wake commands belong to conversation history.
            # Do not copy the same intervention into ambient memory.
            buf = self.context
            log_event(
                "ui",
                "submit.done",
                level="INFO",
                state=str(getattr(outcome, "state", "") or ""),
                intent=getattr(outcome, "intent", None),
                route=getattr(outcome, "route", None),
                route_reason=getattr(outcome, "route_reason", None),
                command_len=len(command),
                result_len=len(str(getattr(outcome, "result_text", "") or "")),
                context_enabled=bool(
                    getattr(getattr(buf, "config", None), "enabled", False)
                ),
                buffer_fragments=len(buf) if buf is not None else 0,
                request_id=handle.request_id,
                mq_request_id=getattr(item, "request_id", None),
                interaction_id=getattr(handle, "interaction_id", None) or None,
            )
            try:
                from listen.logging_util import log_conversation_event

                intent = getattr(outcome, "intent", None)
                route = getattr(outcome, "route", None)
                if intent or route:
                    decide_ms = getattr(outcome, "decide_ms", None)
                    log_conversation_event(
                        "laya",
                        str(intent or route or ""),
                        intent=intent,
                        route=route,
                        route_reason=getattr(outcome, "route_reason", None),
                        decide_ms=decide_ms if decide_ms else None,
                        request_id=handle.request_id,
                    )
                state = str(getattr(outcome, "state", "") or "")
                if state.casefold() in {"cancelled", "canceled"}:
                    log_conversation_event(
                        "canceled",
                        command,
                        request_id=handle.request_id,
                    )
                elif state.casefold() in {"rejected", "error"}:
                    log_conversation_event(
                        "rejected" if state.casefold() == "rejected" else "failed",
                        str(getattr(outcome, "result_text", "") or ""),
                        request_id=handle.request_id,
                    )
            except Exception:
                pass
            payload = self._serialize_outcome(outcome, request_id=handle.request_id)
            payload["mq_request_id"] = getattr(item, "request_id", None)
            payload["execute_allowed"] = execute
            try:
                import os
                if os.environ.get("VEGA_MQ_TEXT_TRACE", "").strip() in {"1", "true", "yes"}:
                    from listen.logging_util import log_event
                    log_event(
                        "mq",
                        "mq.text_trace",
                        level="INFO",
                        request_id=getattr(item, "request_id", None),
                        service_request_id=handle.request_id,
                        input_text=command[:500],
                        output_text=str(getattr(outcome, "result_text", "") or "")[:500],
                        state=str(getattr(outcome, "state", "") or ""),
                        intent=getattr(outcome, "intent", None),
                        route=getattr(outcome, "route", None),
                    )
            except Exception:
                pass
            return payload
        except Exception as exc:  # noqa: BLE001
            return {
                "state": "Error",
                "transcript": command,
                "intent": None,
                "model_score": None,
                "result_text": str(exc),
                "decide_ms": 0.0,
                "tool_ms": 0.0,
                "details_json": str(exc),
                "request_id": handle.request_id,
                "mq_request_id": getattr(item, "request_id", None),
                "response_phase": "failed",
                "response_source": "none",
                "response_text": str(exc),
                "response_label": "",
                "response_show_answer": True,
            }
        finally:
            with self._lock:
                if self._active_handle is handle:
                    self.service.clear_active(handle)
                    self._active_handle = None

    def _mq_wait_speech(self, item: Any, cancel_event: Any) -> str:
        # Pass app config so tts_enabled(prompt_config) matches SpeechScheduler.
        return wait_associated_speech(
            item,
            cancel_event,
            prompt_config=self.service.config.raw,
        )

    def _mq_cancel_hooks(self, item: Any) -> None:
        del item
        try:
            self.service.cancel()
        except Exception:
            pass
        try:
            self.speech.cancel()
        except Exception:
            pass
        try:
            from context.tts_local import get_speech_queue

            get_speech_queue().cancel(release_gate=True)
        except Exception:
            pass
        try:
            self.service.clear_orch_progress()
        except Exception:
            pass
        with self._lock:
            handle = self._active_handle
            if handle is not None:
                try:
                    self.service.clear_active(handle)
                except Exception:
                    pass
                self._active_handle = None

    def _mq_on_outcome(self, item: Any, payload: dict[str, Any]) -> None:
        holder = self._mq_outcome_holder
        holder["seq"] = int(payload.get("mq_seq") or holder.get("seq") or 0)
        holder["outcome"] = dict(payload)
        if str(getattr(item, "kind", "") or "") == "voice_command":
            mirrored = dict(payload)
            mirrored["from_always_listen"] = True
            self._window_holder["always_result_seq"] = (
                int(self._window_holder.get("always_result_seq") or 0) + 1
            )
            mirrored["always_result_seq"] = self._window_holder["always_result_seq"]
            self._window_holder["always_result"] = mirrored

    def get_message_queue(self) -> dict[str, Any]:
        snap = self._mq.snapshot()
        last = self._mq.last_outcome()
        return {
            **snap,
            "last_outcome": last,
            "last_outcome_seq": int(snap.get("last_outcome_seq") or 0),
        }

    def get_mq_outcome(self, after_seq: int = 0) -> dict[str, Any]:
        last = self._mq.last_outcome()
        seq = int((last or {}).get("mq_seq") or 0)
        if last is None or seq <= int(after_seq or 0):
            return {"ok": True, "has_outcome": False, "seq": seq}
        return {"ok": True, "has_outcome": True, "seq": seq, "outcome": last}

    def stop_next(
        self,
        target_request_id: str | None = None,
        client_click_ms: float | None = None,
    ) -> dict[str, Any]:
        """S/N: cancel the targeted active turn + speech and advance the queue."""
        import time as _time
        from listen.logging_util import log_event

        entry_ms = _time.time() * 1000.0
        log_event(
            "ui",
            "mq.stop_next_enter",
            level="INFO",
            target_request_id=target_request_id,
            client_click_ms=client_click_ms,
            handler_entry_ms=entry_ms,
        )
        result = self._mq.stop_next(
            target_request_id=target_request_id,
            client_click_ms=client_click_ms,
        )
        ack_ms = _time.time() * 1000.0
        result = dict(result)
        result["gui_ack_ms"] = ack_ms
        if client_click_ms is not None:
            result["click_to_handler_ms"] = round(entry_ms - float(client_click_ms), 3)
            result["click_to_ack_ms"] = round(ack_ms - float(client_click_ms), 3)
        log_event(
            "ui",
            "mq.stop_next",
            level="INFO",
            action=result.get("action"),
            reason=result.get("reason"),
            target_request_id=target_request_id,
            canceled_request_id=result.get("canceled_request_id"),
            pending=result.get("pending"),
            client_click_ms=client_click_ms,
            handler_entry_ms=entry_ms,
            cancel_applied_ms=result.get("cancel_applied_ms"),
            audio_terminated_ms=result.get("audio_terminated_ms"),
            gui_ack_ms=ack_ms,
            click_to_handler_ms=result.get("click_to_handler_ms"),
            click_to_ack_ms=result.get("click_to_ack_ms"),
        )
        return result

    def cancel_pending_request(self, request_id: str) -> dict[str, Any]:
        return self._mq.cancel_pending(str(request_id or ""))

    def cancel(self) -> dict[str, str]:
        # Legacy alias: S/N without a target id (cancels whatever is active).
        self.stop_next()
        try:
            self.speech.cancel()
        except Exception:
            pass
        return {"state": "Cancelled"}

    def get_response_progress(self) -> dict[str, Any]:
        """Poll orchestration phase for Response Panel (no evaluate_js).

        Returns in-progress Thinking / Retrieving / Finalizing placeholders only
        — never intermediate LLM drafts or buffer text.
        """
        snap = self.service.get_orch_progress()
        active = bool(snap.get("active"))
        raw_phase = snap.get("phase")
        streamed = str(snap.get("streamed_text") or "")
        ack = str(snap.get("ack") or "")
        # Keep legacy phase mapping for placeholders, but allow stream phases through.
        mapped = map_orch_phase(str(raw_phase)) if active and raw_phase else None
        phase = str(raw_phase or mapped or "") if active else None
        if streamed:
            display = streamed
        elif ack and phase in {"acknowledging", "thinking", "tool", None, ""}:
            display = ack
        else:
            display = placeholder_for_phase(mapped) if mapped else (ack or "")
        return {
            "active": active,
            "phase": phase or mapped,
            "iteration": int(snap.get("iteration") or 0),
            "request_id": snap.get("request_id"),
            "text": display,
            "streamed_text": streamed,
            "ack": ack,
            "tool": snap.get("tool") or "",
            "tool_status": snap.get("tool_status") or "",
            "tool_state": snap.get("tool_state") or "",
            "ttft_ms": snap.get("ttft_ms"),
            "conversation_id": snap.get("conversation_id") or "",
            "turn_id": snap.get("turn_id") or "",
            "source_label": "Qwen" if active else "",
            "source": SOURCE_QWEN if active else "none",
        }

    def set_details_open(self, open_: bool) -> None:
        if self._presentation_mode in {
            MODE_COMPANION,
            MODE_COLLAPSING,
            MODE_EXPANDING,
        }:
            return
        window = self._window_holder.get("window")
        if window is None:
            return
        height = self._details_height if open_ else self._compact_height
        try:
            window.resize(self._width, height)
        except Exception:  # noqa: BLE001
            pass

    def _serialize_outcome(
        self, outcome: Any, *, request_id: int | None = None
    ) -> dict[str, Any]:
        panel = build_response_panel(
            state=str(getattr(outcome, "state", "") or ""),
            intent=getattr(outcome, "intent", None),
            result_text=getattr(outcome, "result_text", None),
            executed=bool(getattr(outcome, "executed", False)),
        )
        ctx_raw = self.service.config.raw.get("context", {}) or {}
        vema_raw = self.service.config.raw.get("vema", {}) or {}
        from context.generative_model import resolve_generative_model

        generative_model = resolve_generative_model(self.service.config.raw)
        if panel.source == "maestro":
            generative_model = str(
                vema_raw.get("ollama_model") or generative_model or ""
            ).strip() or generative_model
        orch = build_orch_diagnostics(
            route=getattr(outcome, "route", None),
            model=generative_model or None,
            iterations=getattr(outcome, "orch_iterations", None),
            context_chars=getattr(outcome, "orch_context_chars", None),
            estimated_tokens=getattr(outcome, "orch_estimated_tokens", None),
            latency_ms=float(outcome.tool_ms)
            if panel.source in {"qwen", "maestro"} and outcome.tool_ms
            else None,
            final_status=getattr(outcome, "orch_status", None),
            phases=getattr(outcome, "orch_phases", ()) or (),
            reason=getattr(outcome, "orch_reason", None),
            prompt_version=getattr(outcome, "orch_prompt_version", None),
        )
        details = {
            "confidence": outcome.confidence,
            "decide_ms": round(outcome.decide_ms, 1),
            "tool_ms": round(outcome.tool_ms, 1),
            "server_eval_ms": None
            if outcome.server_eval_ms is None
            else round(outcome.server_eval_ms, 1),
            "executed": outcome.executed,
            "model": self.service.client.model,
            "threshold": self.service.client.acceptance_threshold,
            "preview_only_intents": sorted(self.service.preview_only_intents),
            "input": self.speech.mode,
            "intent_label": _INTENT_LABELS.get(outcome.intent or "", outcome.intent),
            "route": getattr(outcome, "route", None),
            "route_confidence": getattr(outcome, "route_confidence", None),
            "route_reason": getattr(outcome, "route_reason", "") or None,
            "raw_decision": outcome.raw_decision,
            "response_source": panel.source,
            "response_phase": panel.phase,
            "generative_model": generative_model or None,
            "generative_ms": round(outcome.tool_ms, 1)
            if panel.source in {"qwen", "maestro"} and outcome.tool_ms
            else None,
            "request_id": request_id,
            # Orch diagnostics — chars/tokens/status only; no buffer text.
            **orch,
        }
        if details["route_confidence"] is not None:
            details["route_confidence"] = round(float(details["route_confidence"]), 3)
        # Safety: never leak prompt/transcript dumps into Details JSON.
        for banned in ("prompt_context", "buffer_text", "transcript_dump", "fragments"):
            details.pop(banned, None)
        # 0.0.131 structured VEMA confirmation for Aqua.
        vema_candidates = getattr(outcome, "vema_candidates", None) or []
        vema_pending = bool(getattr(outcome, "vema_pending", False))
        try:
            from context.vema_confirmation import get_confirmation_machine

            snap = get_confirmation_machine().snapshot()
            if not vema_candidates:
                vema_candidates = list(snap.get("candidates") or [])
            if snap.get("pending"):
                vema_pending = True
        except Exception:
            snap = {}
        return {
            "state": outcome.state,
            "transcript": outcome.transcript,
            "intent": outcome.intent,
            "model_score": outcome.model_score,
            "result_text": outcome.result_text,
            "decide_ms": outcome.decide_ms,
            "tool_ms": outcome.tool_ms,
            "details_json": json.dumps(details, indent=2, ensure_ascii=False),
            "request_id": request_id,
            "executed": bool(getattr(outcome, "executed", False)),
            "response_phase": panel.phase,
            "response_source": panel.source,
            "response_text": panel.text,
            "response_label": panel.label,
            "response_show_answer": panel.show_answer,
            "skip_speech": bool(getattr(outcome, "skip_speech", False)),
            "vema_pending": vema_pending,
            "vema_phase": str(
                getattr(outcome, "vema_phase", "") or snap.get("phase") or ""
            ),
            "vema_txn_id": str(
                getattr(outcome, "vema_txn_id", "") or snap.get("txn_id") or ""
            ),
            "vema_candidates": vema_candidates,
            "spoken_summary": str(getattr(outcome, "spoken_summary", "") or ""),
        }


    def get_always_listen(self) -> dict[str, Any]:
        snap = self.always.snapshot()
        out = {
            "enabled": snap.enabled,
            "phase": snap.phase,
            "locale": snap.locale,
            "on_device": snap.on_device,
            "engine": snap.engine,
            "locales": snap.locales,
            "engines": snap.engines,
            "last_text": snap.last_text,
            "last_command": snap.last_command,
            "wake_armed": bool(getattr(snap, "wake_armed", False)),
            "listener_pid": snap.listener_pid,
            "binary_ok": snap.binary_ok,
            "recovery_attempt": snap.recovery_attempt,
            "extended_state": getattr(snap, "extended_state", "idle"),
            "extended_text": getattr(snap, "extended_text", "") or "",
            "extended_partial": getattr(snap, "extended_partial", "") or "",
            "extended_elapsed_s": float(getattr(snap, "extended_elapsed_s", 0.0) or 0.0),
            "extended_char_count": int(getattr(snap, "extended_char_count", 0) or 0),
            "extended_error": getattr(snap, "extended_error", None),
        }
        result = self._window_holder.get("always_result")
        if result is not None:
            out["last_result"] = result
            out["always_result_seq"] = int(
                self._window_holder.get("always_result_seq") or 0
            )
        return out

    def extended_voice_finish(self) -> dict[str, Any]:
        """UI Send — submit the assembled extended request once."""
        try:
            self.always.extended_finish()
        except Exception as exc:  # noqa: BLE001
            return {**self.get_always_listen(), "error": str(exc)}
        return self.get_always_listen()

    def extended_voice_cancel(self) -> dict[str, Any]:
        """UI Cancel — discard extended capture with no Laya/Qwen/tools."""
        try:
            self.always.extended_cancel()
        except Exception as exc:  # noqa: BLE001
            return {**self.get_always_listen(), "error": str(exc)}
        return self.get_always_listen()

    def set_always_listen_locale(self, locale: str) -> dict[str, Any]:
        try:
            self.always.set_locale(str(locale or ""))
        except Exception as exc:  # noqa: BLE001
            return {**self.get_always_listen(), "error": str(exc)}
        return self.get_always_listen()

    def set_always_listen_engine(self, engine: str) -> dict[str, Any]:
        try:
            self.always.set_engine(str(engine or "apple"))
        except Exception as exc:  # noqa: BLE001
            return {**self.get_always_listen(), "error": str(exc)}
        return self.get_always_listen()

    def set_always_listen_on_device(self, on_device: bool) -> dict[str, Any]:
        try:
            self.always.set_on_device(bool(on_device))
        except Exception as exc:  # noqa: BLE001
            return {**self.get_always_listen(), "error": str(exc)}
        return self.get_always_listen()

    def set_always_listen(self, enabled: bool) -> dict[str, Any]:
        # Return immediately; start/stop on a worker so TCC dialogs never
        # freeze the WebView/main runloop (beachball / stuck Allow sheet).
        want = bool(enabled)

        def _bg() -> None:
            try:
                self.always.set_enabled(want)
            except Exception as exc:  # noqa: BLE001
                print(f"Always Listening toggle failed: {exc}", file=sys.stderr)

        threading.Thread(target=_bg, name="vega-api-always", daemon=True).start()
        snap = self.get_always_listen()
        if want and not snap.get("enabled"):
            snap = {**snap, "enabled": True, "phase": "starting"}
        elif not want:
            snap = {**snap, "enabled": False, "phase": "disabled"}
        return snap

    def get_context_settings(self) -> dict[str, Any]:
        cfg = self.context.config
        return {
            "enabled": bool(cfg.enabled),
            "retention_minutes": seconds_to_minutes(cfg.retention_seconds),
            "retention_seconds": float(cfg.retention_seconds),
            "fragment_count": len(self.context),
        }

    def set_context_enabled(self, enabled: bool) -> dict[str, Any]:
        """Opt-in toggle. Turning off clears the RAM buffer immediately."""
        want = bool(enabled)
        cfg = self.context.config
        new_cfg = ContextConfig(
            enabled=want,
            retention_seconds=cfg.retention_seconds,
            segment_gap_seconds=cfg.segment_gap_seconds,
            hard_gap_seconds=cfg.hard_gap_seconds,
            dedupe_seconds=cfg.dedupe_seconds,
            max_fragments=cfg.max_fragments,
            max_chars=cfg.max_chars,
        )
        self.context.configure(new_cfg)
        if not want:
            self.context.clear()
            clear_orchestration_conversation()
        try:
            update_context_toml(self._config_path, enabled=want)
        except Exception as exc:  # noqa: BLE001
            return {**self.get_context_settings(), "error": str(exc)}
        return self.get_context_settings()

    def set_context_retention_minutes(self, minutes: float | int) -> dict[str, Any]:
        seconds = minutes_to_seconds(minutes)
        cfg = self.context.config
        new_cfg = ContextConfig(
            enabled=cfg.enabled,
            retention_seconds=seconds,
            segment_gap_seconds=cfg.segment_gap_seconds,
            hard_gap_seconds=cfg.hard_gap_seconds,
            dedupe_seconds=cfg.dedupe_seconds,
            max_fragments=cfg.max_fragments,
            max_chars=cfg.max_chars,
        )
        self.context.configure(new_cfg)
        self.context.expire()
        try:
            update_context_toml(self._config_path, retention_seconds=seconds)
        except Exception as exc:  # noqa: BLE001
            return {**self.get_context_settings(), "error": str(exc)}
        return self.get_context_settings()

    def clear_context(self) -> dict[str, Any]:
        self.context.clear()
        clear_orchestration_conversation()
        try:
            reset_vega_core_session(reason="clear_context")
        except Exception:
            pass
        return self.get_context_settings()

    def get_generative_model_settings(self) -> dict[str, Any]:
        """Installed Ollama models, configured chat model, and resident models."""
        from context.generative_model import (
            FALLBACK_MODEL,
            list_loaded_ollama_models,
            list_ollama_model_names,
            model_is_loaded,
            ollama_base_url,
            resolve_generative_model,
        )

        raw = self.service.config.raw
        selected = resolve_generative_model(raw)
        base = ollama_base_url(raw)
        ok, names, detail = list_ollama_model_names(base_url=base)
        pok, loaded, pdetail = list_loaded_ollama_models(base_url=base)
        options = list(names)
        loaded_name = ""
        for name in loaded:
            if model_is_loaded(selected, [name]) or name == selected:
                loaded_name = name
                break
        if not loaded_name and loaded:
            loaded_name = loaded[0]
        return {
            "selected": selected,
            "configured": selected,
            "loaded": loaded_name,
            "loaded_models": loaded,
            "fallback": FALLBACK_MODEL,
            "options": options,
            "ollama_ok": ok,
            "ollama_detail": detail if ok else detail,
            "residency_ok": pok,
            "residency_detail": pdetail,
            "base_url": base,
            "empty": bool(ok and not options),
        }

    def set_generative_model(self, model: str) -> dict[str, Any]:
        """Compatibility entry. Persist only after a verified load."""
        return self.apply_generative_model(model)

    def apply_generative_model(self, model: str) -> dict[str, Any]:
        """Load the chosen installed model, verify residency, then persist."""
        from context.generative_model import (
            FALLBACK_MODEL,
            apply_generative_model_to_raw,
            list_ollama_model_names,
            load_ollama_model,
            local_config_path,
            ollama_base_url,
            resolve_generative_model,
        )
        from context.pydantic_ai_backend import invalidate_pydantic_agent

        snap = self._mq.snapshot()
        if snap.get("has_work") or snap.get("busy"):
            return {
                **self.get_generative_model_settings(),
                "error": "VEGA is busy. Apply the model when idle.",
            }
        previous = resolve_generative_model(self.service.config.raw)
        cleaned = str(model or "").strip() or FALLBACK_MODEL
        base = ollama_base_url(self.service.config.raw)
        ok, names, detail = list_ollama_model_names(base_url=base)
        if not ok:
            return {**self.get_generative_model_settings(), "error": f"Ollama unavailable: {detail}"}
        if cleaned not in names:
            return {
                **self.get_generative_model_settings(),
                "error": f"Model is not installed: {cleaned}",
            }
        loaded_ok, load_detail = load_ollama_model(cleaned, base_url=base)
        if not loaded_ok:
            # Recover the previous model when the new load fails.
            if previous and previous != cleaned:
                load_ollama_model(previous, base_url=base)
            return {
                **self.get_generative_model_settings(),
                "error": f"Could not load {cleaned}: {load_detail}",
            }
        apply_generative_model_to_raw(self.service.config.raw, cleaned)
        try:
            update_generative_model_toml(
                local_config_path(self._config_path), model=cleaned
            )
        except Exception as exc:  # noqa: BLE001
            apply_generative_model_to_raw(self.service.config.raw, previous)
            if previous:
                load_ollama_model(previous, base_url=base)
            return {**self.get_generative_model_settings(), "error": str(exc)}
        try:
            invalidate_pydantic_agent(reason=f"model_change:{cleaned}")
        except Exception:
            pass
        return self.get_generative_model_settings()

    def get_memory_glance(self) -> dict[str, Any]:
        """Compact real memory glance for the response footer. No invented values."""
        try:
            from context.vega_core.operations import system_status

            payload = system_status()
            result = payload.get("result") if isinstance(payload, dict) else {}
            rows = []
            if isinstance(result, dict):
                sections = result.get("sections") or {}
                mem = sections.get("memory") if isinstance(sections, dict) else None
                if isinstance(mem, list):
                    rows = mem
            values = {}
            for row in rows:
                if isinstance(row, dict) and row.get("metric"):
                    values[str(row.get("metric"))] = row.get("value")
            def _num(key):
                raw = values.get(key)
                try:
                    return int(raw)
                except Exception:
                    return None
            total = _num("mem_physical_total_bytes")
            used = _num("mem_used_approx_bytes")
            free = _num("mem_free_bytes")
            avail = _num("mem_available_approx_bytes")
            if avail is None and total is not None and used is not None:
                avail = max(0, total - used)
            def gib(n):
                if n is None:
                    return None
                return round(n / (1024 ** 3), 1)
            return {
                "ok": total is not None and used is not None,
                "total_bytes": total,
                "used_bytes": used,
                "available_bytes": avail,
                "free_bytes": free,
                "used_gib": gib(used),
                "available_gib": gib(avail),
                "total_gib": gib(total),
            }
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}

    def get_vema_settings(self) -> dict[str, Any]:
        raw = self.service.config.raw.get("vema", {}) or {}
        cfg = VemaConfig.from_mapping(raw)
        return {
            "enabled": bool(cfg.enabled),
            "dry_run": bool(cfg.dry_run),
            "ollama_model": str(cfg.ollama_model),
            "transport": str(cfg.transport),
            # Effective runtime flag (config.toml ⊕ config.local.toml merge).
            "safe_session_continuity": bool(cfg.safe_session_continuity),
            "smart_session_client": bool(cfg.smart_session_client),
        }

    def _invalidate_vema_clients(self) -> None:
        """Drop lazy Maestro / sanitize clients so next wake rebuilds from raw."""
        self.service._maestro_client = None
        self.service._vema_sanitize_client = None

    def _apply_vema_raw(
        self,
        *,
        enabled: bool | None = None,
        dry_run: bool | None = None,
        ollama_model: str | None = None,
    ) -> dict[str, Any]:
        raw = self.service.config.raw.setdefault("vema", {})
        if enabled is not None:
            raw["enabled"] = bool(enabled)
        if dry_run is not None:
            raw["dry_run"] = bool(dry_run)
        if ollama_model is not None:
            raw["ollama_model"] = str(ollama_model).strip()
        self._invalidate_vema_clients()
        return self.get_vema_settings()

    def get_vema_confirmation(self) -> dict[str, Any]:
        """Snapshot of the Python-owned VEMA confirmation state machine."""
        try:
            from context.vema_confirmation import get_confirmation_machine

            return get_confirmation_machine().snapshot()
        except Exception as exc:  # noqa: BLE001
            return {"phase": "idle", "pending": False, "error": str(exc)}

    def vema_confirm(self, ordinal: int | None = None) -> dict[str, Any]:
        """Explicit Aqua Confirm — binds session; executes only when Execute mode."""
        from context.vema_confirmation import get_confirmation_machine
        from context.vema_speech import speak_vema_summary
        from context.vema_authorized_egress import (
            AuthorizedMaestroEgress,
            AuthzContext,
            WorkMode,
        )
        from context.maestro_client import VemaConfig

        execute = False
        try:
            execute = bool(getattr(self, "_last_execute_allowed", False))
        except Exception:
            execute = False
        # Prefer live checkbox via service active handle if present.
        with self._lock:
            h = self._active_handle
            if h is not None:
                execute = bool(getattr(h, "execute_allowed", False))
        # If no active turn, read execute from a soft flag set by submit.
        execute = bool(getattr(self, "_ui_execute_checked", execute))

        machine = get_confirmation_machine()
        handled = machine.confirm(
            ordinal=int(ordinal) if ordinal not in (None, "", False) else None,
            create=False,
            execute_allowed=execute,
            client_request_id="",
        )
        result_text = handled.message
        executed = False
        state = "Completed"
        if handled.action in {"cancelled", "rejected"}:
            state = "Rejected"
        elif handled.execute_authorized and handled.binding is not None:
            vema_raw = self.service.config.raw.get("vema", {}) or {}
            cfg = VemaConfig.from_mapping(vema_raw)
            client = None
            try:
                client = self.service._maestro() if cfg.enabled else None
            except Exception:
                client = None
            if client is None:
                state = "Rejected"
                result_text = "Maestro client unavailable after confirm."
            else:
                mode = (
                    WorkMode.CONFIRMED_CREATE
                    if handled.action == "execute_create"
                    else WorkMode.CONFIRMED_RESUME
                )
                authz = AuthzContext(
                    execute_allowed=True,
                    operator_text=handled.txn.original_user_text if handled.txn else "",
                    forward_prompt=handled.txn.prompt if handled.txn else "",
                    mode=mode,
                    session_ref=handled.binding.session_ref if handled.binding else "",
                    prefer="create" if handled.action == "execute_create" else "resume",
                )
                eg = AuthorizedMaestroEgress(client, vema_cfg=cfg).submit_work(authz)
                result_text = eg.text or handled.message
                executed = bool(eg.remote_work and eg.ok)
                state = "Completed" if eg.ok else "Rejected"
                machine.consume_execute_auth()
        try:
            speak_vema_summary(
                handled.spoken_summary or result_text,
                prompt_config=self.service.config.raw,
            )
        except Exception:
            pass
        snap = machine.snapshot()
        return {
            "state": state,
            "result_text": result_text,
            "response_text": result_text,
            "executed": executed,
            "vema_pending": bool(snap.get("pending")),
            "vema_phase": snap.get("phase"),
            "vema_txn_id": snap.get("txn_id"),
            "vema_candidates": snap.get("candidates") or handled.candidates,
            "spoken_summary": handled.spoken_summary,
            "action": handled.action,
            "skip_speech": False,
            "response_phase": "answer",
            "response_show_answer": True,
        }

    def vema_reject(self) -> dict[str, Any]:
        """Explicit Aqua Reject — clears pending confirmation; releases MQ path."""
        from context.vema_confirmation import get_confirmation_machine
        from context.vema_speech import speak_vema_summary

        handled = get_confirmation_machine().reject()
        try:
            speak_vema_summary(
                handled.spoken_summary,
                prompt_config=self.service.config.raw,
            )
        except Exception:
            pass
        return {
            "state": "Rejected",
            "result_text": handled.message,
            "response_text": handled.message,
            "executed": False,
            "vema_pending": False,
            "vema_phase": "idle",
            "vema_candidates": [],
            "spoken_summary": handled.spoken_summary,
            "action": "cancelled",
            "skip_speech": False,
            "response_phase": "answer",
            "response_show_answer": True,
        }

    def vema_select_candidate(self, ordinal: int) -> dict[str, Any]:
        """Select a candidate index without executing remote work."""
        from context.vema_confirmation import get_confirmation_machine
        from context.vema_speech import speak_vema_summary

        handled = get_confirmation_machine().select_candidate(int(ordinal))
        try:
            speak_vema_summary(
                handled.spoken_summary,
                prompt_config=self.service.config.raw,
            )
        except Exception:
            pass
        snap = get_confirmation_machine().snapshot()
        return {
            "state": "Completed",
            "result_text": handled.message,
            "response_text": handled.message,
            "executed": False,
            "vema_pending": True,
            "vema_phase": snap.get("phase"),
            "vema_candidates": snap.get("candidates") or handled.candidates,
            "spoken_summary": handled.spoken_summary,
            "action": handled.action,
            "response_phase": "answer",
            "response_show_answer": True,
        }

    def set_vema_enabled(self, enabled: bool) -> dict[str, Any]:
        """Opt-in Maestro (VEMA) handoff. Default off."""
        want = bool(enabled)
        snap = self._apply_vema_raw(enabled=want)
        try:
            update_vema_toml(self._config_path, enabled=want)
        except Exception as exc:  # noqa: BLE001
            return {**snap, "error": str(exc)}
        return snap

    def set_vema_dry_run(self, dry_run: bool) -> dict[str, Any]:
        want = bool(dry_run)
        snap = self._apply_vema_raw(dry_run=want)
        try:
            update_vema_toml(self._config_path, dry_run=want)
        except Exception as exc:  # noqa: BLE001
            return {**snap, "error": str(exc)}
        return snap

    def set_vema_ollama_model(self, model: str) -> dict[str, Any]:
        value = str(model or "").strip()
        snap = self._apply_vema_raw(ollama_model=value)
        try:
            update_vema_toml(self._config_path, ollama_model=value)
        except Exception as exc:  # noqa: BLE001
            return {**snap, "error": str(exc)}
        return snap

    def get_tts_playback(self) -> dict[str, Any]:
        """Live TTS playback for mascot Speaking (poll-friendly)."""
        from context.tts_local import get_speech_queue, tts_enabled

        enabled = bool(tts_enabled(self.service.config.raw))
        snap = get_speech_queue().snapshot()
        turn_open = False
        try:
            from listen.listening_gate import get_listening_gate

            gate = get_listening_gate().diagnostics()
            turn_open = bool(gate.get("turn_open") or gate.get("active"))
        except Exception:
            turn_open = False
        speaking = bool(snap.get("speaking"))
        queued = int(snap.get("queued") or 0)
        phase = str(snap.get("phase") or "idle")
        pending_synth = int(snap.get("pending_synth") or 0)
        epoch = int(snap.get("epoch") or 0)
        # ListeningGate turn_open is NOT mascot activity.
        audible = bool(enabled and phase == "speaking")
        preparing = bool(
            enabled
            and not audible
            and (
                phase == "synthesizing"
                or pending_synth > 0
                or (queued > 0 and phase in {"queued", "synthesizing"})
            )
        )
        pipeline_active = bool(
            enabled and (audible or preparing or queued > 0 or speaking)
        )
        return {
            "enabled": enabled,
            "speaking": speaking,
            "queued": queued,
            "pending_synth": pending_synth,
            "synthesizing": preparing,
            "phase": phase,
            "epoch": epoch,
            "turn_open": turn_open,
            # Speech pipeline only (mascot). Gate remains separate.
            "active": pipeline_active,
            "speaking_playback": audible,
            "assistant_turn_active": bool(snap.get("assistant_turn_active")),
            "speech_turn_complete": bool(snap.get("speech_turn_complete")),
        }

    def get_tts_settings(self) -> dict[str, Any]:
        from context.tts_local import tts_enabled

        raw = self.service.config.raw.get("tts", {}) or {}
        return {
            "enabled": bool(tts_enabled(self.service.config.raw)),
            "voice_en": str(raw.get("voice_en") or "Samantha"),
            "voice_es": str(raw.get("voice_es") or "Mónica"),
            "self_listening_protection": bool(
                raw.get("self_listening_protection", True)
            ),
            "listening_resume_delay_ms": int(
                raw.get("listening_resume_delay_ms", 400) or 400
            ),
        }

    def set_tts_enabled(self, enabled: bool) -> dict[str, Any]:
        """Opt-in spoken replies (local macOS say). Default off."""
        want = bool(enabled)
        raw = self.service.config.raw.setdefault("tts", {})
        raw["enabled"] = want
        # Settings win over a sticky process env for this session.
        import os

        if want:
            os.environ["VEGA_TTS"] = "1"
        else:
            os.environ["VEGA_TTS"] = "0"
            try:
                from context.tts_local import reset_tts

                reset_tts(reason="settings_off")
            except Exception:
                pass
        try:
            update_tts_toml(self._config_path, enabled=want)
        except Exception as exc:  # noqa: BLE001
            return {**self.get_tts_settings(), "error": str(exc)}
        return self.get_tts_settings()



    def model_startup_status(self) -> dict:
        """Per-engine startup readiness for Aqua (pending/loading/ready/failed)."""
        try:
            from context.model_startup import get_startup_report

            return get_startup_report()
        except Exception as exc:  # noqa: BLE001
            return {"phase": "failed", "ready": False, "error": str(exc), "engines": {}}

    def model_startup_retry(self) -> dict:
        """Retry model warmup without restarting the app."""
        try:
            from context.model_startup import retry_model_warmup

            cfg = None
            try:
                cfg = getattr(self, "_config_raw", None) or getattr(
                    getattr(self, "config", None), "raw", None
                )
            except Exception:
                cfg = None
            return retry_model_warmup(cfg if isinstance(cfg, dict) else None)
        except Exception as exc:  # noqa: BLE001
            return {"phase": "failed", "ready": False, "error": str(exc), "engines": {}}

    def show_window(self) -> bool:
        window = self._window_holder.get("window")
        if not window:
            return False
        try:
            window.show()
            window.restore()
            return True
        except Exception:
            return False

    # —— Presentation (Interaction ↔ Companion) ——————————————————————

    def get_presentation(self) -> dict[str, Any]:
        prefs = prefs_from_ui_mapping(self.service.config.ui)
        prefs["mode"] = self._presentation_mode
        geom = self.get_window_geometry()
        prefs["current"] = geom
        return prefs

    def get_window_geometry(self) -> dict[str, Any]:
        window = self._window_holder.get("window")
        if window is None:
            return {"x": None, "y": None, "width": None, "height": None}
        try:
            return {
                "x": int(window.x),
                "y": int(window.y),
                "width": int(window.width),
                "height": int(window.height),
            }
        except Exception:  # noqa: BLE001
            return {"x": None, "y": None, "width": None, "height": None}

    def _ns_window(self) -> Any:
        window = self._window_holder.get("window")
        if window is None:
            return None
        native = getattr(window, "native", None)
        if native is not None:
            return native
        try:
            from webview.platforms import cocoa

            bv = cocoa.BrowserView.instances.get(window.uid)
            return bv.window if bv is not None else None
        except Exception:  # noqa: BLE001
            return None

    def _screen_frames_cocoa(self) -> list[tuple[float, float, float, float]]:
        try:
            import AppKit

            out: list[tuple[float, float, float, float]] = []
            for scr in AppKit.NSScreen.screens():
                f = scr.frame()
                out.append(
                    (
                        float(f.origin.x),
                        float(f.origin.y),
                        float(f.size.width),
                        float(f.size.height),
                    )
                )
            return out
        except Exception:  # noqa: BLE001
            return []

    def _set_min_size(self, width: int, height: int) -> None:
        nsw = self._ns_window()
        if nsw is not None:
            def _mins() -> None:
                import AppKit

                nsw.setMinSize_(AppKit.NSSize(float(width), float(height)))

            try:
                _run_on_main_sync(_mins)
            except Exception:  # noqa: BLE001
                pass
        window = self._window_holder.get("window")
        if window is not None:
            try:
                window.min_size = (int(width), int(height))
            except Exception:  # noqa: BLE001
                pass

    def _apply_companion_chrome(self, companion: bool) -> None:
        """Hide/show traffic lights and tighten min size for Companion.

        AppKit mutations must run on the Cocoa main thread — pywebview API
        methods run on a worker. Off-main setHasShadow_/titlebar aborts with
        EXC_BREAKPOINT "Must only be used from the main thread".
        """
        if companion:
            self._set_min_size(*COMPANION_MIN_SIZE)
        else:
            self._set_min_size(*INTERACTION_MIN_SIZE)
        nsw = self._ns_window()
        if nsw is None:
            return

        def _apply() -> None:
            import AppKit

            if companion:
                try:
                    nsw.setTitle_("")
                    nsw.setTitlebarAppearsTransparent_(True)
                    nsw.setTitleVisibility_(AppKit.NSWindowTitleHidden)
                    # Merge titlebar into content so no grey strip sits above the mascot.
                    mask = int(nsw.styleMask())
                    mask |= int(AppKit.NSWindowStyleMaskFullSizeContentView)
                    nsw.setStyleMask_(mask)
                except Exception:  # noqa: BLE001
                    pass
                for btn in (
                    AppKit.NSWindowCloseButton,
                    AppKit.NSWindowMiniaturizeButton,
                    AppKit.NSWindowZoomButton,
                ):
                    try:
                        b = nsw.standardWindowButton_(btn)
                        if b is not None:
                            b.setHidden_(False)
                    except Exception:  # noqa: BLE001
                        pass
                try:
                    nsw.setHasShadow_(True)
                except Exception:  # noqa: BLE001
                    pass
                # Compact surface must drag natively (WKWebView app-region is unreliable).
                try:
                    nsw.setMovableByWindowBackground_(True)
                except Exception:  # noqa: BLE001
                    pass
            else:
                try:
                    from version import format_version

                    nsw.setTitle_(f"VEGA {format_version()}")
                except Exception:  # noqa: BLE001
                    try:
                        nsw.setTitle_("VEGA")
                    except Exception:  # noqa: BLE001
                        pass
                try:
                    nsw.setTitle_("VEGA")
                    nsw.setTitlebarAppearsTransparent_(True)
                    nsw.setTitleVisibility_(AppKit.NSWindowTitleHidden)
                    mask = int(nsw.styleMask())
                    mask |= int(AppKit.NSWindowStyleMaskFullSizeContentView)
                    nsw.setStyleMask_(mask)
                except Exception:  # noqa: BLE001
                    pass
                for btn in (
                    AppKit.NSWindowCloseButton,
                    AppKit.NSWindowMiniaturizeButton,
                    AppKit.NSWindowZoomButton,
                ):
                    try:
                        b = nsw.standardWindowButton_(btn)
                        if b is not None:
                            b.setHidden_(False)
                    except Exception:  # noqa: BLE001
                        pass
                try:
                    nsw.setMovableByWindowBackground_(False)
                except Exception:  # noqa: BLE001
                    pass

        try:
            _run_on_main_sync(_apply)
        except Exception:  # noqa: BLE001
            pass

    def begin_companion_window_drag(self) -> bool:
        """Start an AppKit window drag from the current mouse event (Companion)."""

        def _apply() -> bool:
            import AppKit

            nsw = self._ns_window()
            if nsw is None:
                return False
            try:
                event = AppKit.NSApp.currentEvent()
                if event is None:
                    return False
                nsw.performWindowDragWithEvent_(event)
                return True
            except Exception:  # noqa: BLE001
                return False

        try:
            return bool(_run_on_main_sync(_apply))
        except Exception:  # noqa: BLE001
            return False

    def set_native_frame(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        *,
        animate: bool = False,
        duration_ms: int | None = None,
    ) -> dict[str, Any]:
        """Set NSWindow frame from pywebview top-left (x, y) coordinates."""
        screens = self._screen_frames_cocoa()
        cx, cy, cw, ch = clamp_topleft_frame(
            float(x), float(y), float(width), float(height), screens
        )
        nsw = self._ns_window()
        if nsw is None:
            window = self._window_holder.get("window")
            if window is not None:
                try:
                    window.resize(int(cw), int(ch))
                    window.move(int(cx), int(cy))
                except Exception:  # noqa: BLE001
                    pass
            return {"ok": False, "x": cx, "y": cy, "width": cw, "height": ch}

        try:
            import AppKit
            from Foundation import NSThread
            from PyObjCTools import AppHelper

            primary = screens[0] if screens else (0.0, 0.0, 0.0, 900.0)
            primary_h = float(primary[3])
            primary_oy = float(primary[1])
            cocoa_y = primary_oy + primary_h - cy - ch
            frame = AppKit.NSMakeRect(float(cx), float(cocoa_y), float(cw), float(ch))
            dur = max(0.0, float(duration_ms or 0) / 1000.0)

            def _apply() -> None:
                if animate and dur > 0.01:
                    AppKit.NSAnimationContext.beginGrouping()
                    try:
                        AppKit.NSAnimationContext.currentContext().setDuration_(dur)
                        nsw.animator().setFrame_display_(frame, True)
                    finally:
                        AppKit.NSAnimationContext.endGrouping()
                else:
                    nsw.setFrame_display_(frame, True)

            # Sync hop — async callAfter races companion chrome and can miss frames.
            _run_on_main_sync(_apply)
            return {"ok": True, "x": cx, "y": cy, "width": cw, "height": ch, "animate": animate}
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "error": str(exc),
                "x": cx,
                "y": cy,
                "width": cw,
                "height": ch,
            }

    def begin_presentation_transition(
        self, want_companion: bool, reduced_motion: bool = False
    ) -> dict[str, Any]:
        """Start Interaction↔Companion morph; returns targets + duration for JS sync."""
        with self._presentation_lock:
            want = bool(want_companion)
            current = self._presentation_mode
            next_mode = next_presentation_state(current, want)
            if next_mode in {MODE_INTERACTION, MODE_COMPANION} and next_mode == current:
                return {
                    "ok": True,
                    "mode": current,
                    "noop": True,
                    "duration_ms": 0,
                    "presentation": self.get_presentation(),
                }

            geom = self.get_window_geometry()
            gx = float(geom["x"] if geom["x"] is not None else 0)
            gy = float(geom["y"] if geom["y"] is not None else 0)
            gw = float(geom["width"] if geom["width"] is not None else self._width)
            gh = float(
                geom["height"] if geom["height"] is not None else self._compact_height
            )

            prefs = prefs_from_ui_mapping(self.service.config.ui)
            duration = transition_duration_ms(bool(reduced_motion))
            screens = self._screen_frames_cocoa()

            if want:
                saved = None
                if prefs["companion_x"] is not None and prefs["companion_y"] is not None:
                    saved = (prefs["companion_x"], prefs["companion_y"])
                tx, ty, tw, th = companion_frame_from_interaction(
                    gx, gy, gw, gh, saved_xy=saved
                )
                # Remember interaction geometry before collapsing.
                try:
                    update_ui_toml(
                        self._config_path,
                        interaction_x=gx,
                        interaction_y=gy,
                        window_width=int(gw),
                        window_height=int(gh),
                    )
                    self.service.config.raw.setdefault("ui", {})
                    self.service.config.raw["ui"]["interaction_x"] = gx
                    self.service.config.raw["ui"]["interaction_y"] = gy
                    self.service.config.raw["ui"]["window_width"] = int(gw)
                    self.service.config.raw["ui"]["window_height"] = int(gh)
                except Exception:  # noqa: BLE001
                    pass
                self._presentation_mode = MODE_COLLAPSING
                self._apply_companion_chrome(True)
            else:
                iw = float(prefs["interaction_width"] or self._width)
                ih = float(prefs["interaction_height"] or self._compact_height)
                if prefs["interaction_x"] is not None and prefs["interaction_y"] is not None:
                    tx, ty = float(prefs["interaction_x"]), float(prefs["interaction_y"])
                else:
                    # Expand around current companion centre.
                    tx = gx + gw / 2.0 - iw / 2.0
                    ty = gy + gh / 2.0 - ih / 2.0
                tw, th = iw, ih
                try:
                    update_ui_toml(
                        self._config_path,
                        companion_x=gx,
                        companion_y=gy,
                    )
                    self.service.config.raw.setdefault("ui", {})
                    self.service.config.raw["ui"]["companion_x"] = gx
                    self.service.config.raw["ui"]["companion_y"] = gy
                except Exception:  # noqa: BLE001
                    pass
                self._presentation_mode = MODE_EXPANDING
                self._apply_companion_chrome(False)

            tx, ty, tw, th = clamp_topleft_frame(tx, ty, tw, th, screens)
            native = self.set_native_frame(
                tx, ty, tw, th, animate=True, duration_ms=duration
            )
            return {
                "ok": True,
                "noop": False,
                "mode": self._presentation_mode,
                "want_companion": want,
                "duration_ms": duration,
                "from": {"x": gx, "y": gy, "width": gw, "height": gh},
                "to": {"x": tx, "y": ty, "width": tw, "height": th},
                "native": native,
                "presentation": self.get_presentation(),
            }

    def complete_presentation_transition(self, companion: bool) -> dict[str, Any]:
        """Mark transition settled and persist mode + geometry."""
        with self._presentation_lock:
            settled = MODE_COMPANION if companion else MODE_INTERACTION
            self._presentation_mode = settled
            self._apply_companion_chrome(settled == MODE_COMPANION)
            geom = self.get_window_geometry()
            try:
                if settled == MODE_COMPANION:
                    update_ui_toml(
                        self._config_path,
                        presentation_mode=MODE_COMPANION,
                        companion_x=geom.get("x"),
                        companion_y=geom.get("y"),
                    )
                else:
                    update_ui_toml(
                        self._config_path,
                        presentation_mode=MODE_INTERACTION,
                        interaction_x=geom.get("x"),
                        interaction_y=geom.get("y"),
                        window_width=geom.get("width"),
                        window_height=geom.get("height"),
                    )
                ui = self.service.config.raw.setdefault("ui", {})
                ui["presentation_mode"] = settled
                if geom.get("x") is not None:
                    key = "companion_x" if companion else "interaction_x"
                    ui[key] = geom["x"]
                if geom.get("y") is not None:
                    key = "companion_y" if companion else "interaction_y"
                    ui[key] = geom["y"]
                if not companion:
                    if geom.get("width") is not None:
                        ui["window_width"] = int(geom["width"])
                        self._width = int(geom["width"])
                    if geom.get("height") is not None:
                        ui["window_height"] = int(geom["height"])
                        self._compact_height = int(geom["height"])
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": str(exc), "presentation": self.get_presentation()}
            return {"ok": True, "presentation": self.get_presentation()}

    def set_chrome_title(self, title: str) -> bool:
        """Set the native window title. Settings uses its own title."""
        want = str(title or "VEGA").strip() or "VEGA"
        native = self._ns_window()
        if native is None:
            return False

        def _apply() -> None:
            try:
                native.setTitle_(want)
            except Exception:
                pass

        try:
            from PyObjCTools import AppHelper

            AppHelper.callAfter(_apply)
        except Exception:
            _apply()
        return True

    def set_always_on_top(self, enabled: bool) -> dict[str, Any]:
        want = bool(enabled)
        window = self._window_holder.get("window")
        if window is not None:
            try:
                window.on_top = want
            except Exception:  # noqa: BLE001
                pass
        try:
            update_ui_toml(self._config_path, always_on_top=want)
            self.service.config.raw.setdefault("ui", {})["always_on_top"] = want
        except Exception as exc:  # noqa: BLE001
            return {**self.get_presentation(), "error": str(exc)}
        return self.get_presentation()

    def persist_companion_position(self) -> dict[str, Any]:
        geom = self.get_window_geometry()
        if geom.get("x") is None or geom.get("y") is None:
            return {"ok": False, "presentation": self.get_presentation()}
        try:
            update_ui_toml(
                self._config_path,
                companion_x=geom["x"],
                companion_y=geom["y"],
            )
            ui = self.service.config.raw.setdefault("ui", {})
            ui["companion_x"] = geom["x"]
            ui["companion_y"] = geom["y"]
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "presentation": self.get_presentation()}

    def show_companion_menu(self) -> bool:
        """Native context menu: Expand · Always on Top · Settings · Quit."""
        try:
            import AppKit
            from Foundation import NSNumber, NSThread
            from PyObjCTools import AppHelper
        except Exception:
            return False

        Target = _vega_menu_target_class()

        def _expand(_sender=None) -> None:
            # JS listens via poll; also poke evaluate_js when safe.
            self._window_holder["presentation_menu_action"] = "expand"

        def _toggle_aot(_sender=None) -> None:
            cur = bool(self.service.config.ui.get("always_on_top", False))
            self.set_always_on_top(not cur)
            self._window_holder["presentation_menu_action"] = "aot"

        def _settings(_sender=None) -> None:
            self._window_holder["presentation_menu_action"] = "settings"

        def _quit(_sender=None) -> None:
            self.quit_vega()

        def _build_and_pop() -> None:
            callbacks = [_expand, _toggle_aot, _settings, _quit]
            # Retain callbacks on the class list used by VegaMenuTarget.
            start = len(Target._callbacks)
            Target._callbacks.extend(callbacks)
            menu = AppKit.NSMenu.alloc().init()
            labels = [
                ("Expand VEGA", start + 0, ""),
                ("Always on Top", start + 1, ""),
                ("Settings…", start + 2, ""),
                ("Quit VEGA", start + 3, "q"),
            ]
            target = Target.alloc().init()
            self._companion_menu_target = target
            for title, idx, key in labels:
                item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                    title, "act:", key
                )
                item.setTarget_(target)
                item.setRepresentedObject_(NSNumber.numberWithInteger_(idx))
                if title == "Always on Top":
                    on = bool(self.service.config.ui.get("always_on_top", False))
                    item.setState_(
                        AppKit.NSControlStateValueOn if on else AppKit.NSControlStateValueOff
                    )
                menu.addItem_(item)
                if title == "Settings…":
                    menu.addItem_(AppKit.NSMenuItem.separatorItem())

            view = None
            nsw = self._ns_window()
            if nsw is not None:
                view = nsw.contentView()
            mouse = AppKit.NSEvent.mouseLocation()
            if view is not None:
                local = view.window().convertPointFromScreen_(mouse)
                local = view.convertPoint_fromView_(local, None)
                menu.popUpMenuPositioningItem_atLocation_inView_(None, local, view)
            else:
                menu.popUpMenuPositioningItem_atLocation_inView_(
                    None, AppKit.NSPoint(mouse.x, mouse.y), None
                )

        if NSThread.isMainThread():
            _build_and_pop()
        else:
            AppHelper.callAfter(_build_and_pop)
        return True

    def poll_presentation_menu_action(self) -> dict[str, Any]:
        action = self._window_holder.pop("presentation_menu_action", None)
        return {"action": action, "presentation": self.get_presentation()}

    def quit_vega(self) -> bool:
        window = self._window_holder.get("window")
        try:
            if window is not None:
                window.destroy()
        except Exception:  # noqa: BLE001
            pass
        try:
            import AppKit

            AppKit.NSApp.terminate_(None)
        except Exception:  # noqa: BLE001
            pass
        return True


def run_app(service: CommandService) -> int:
    try:
        import webview
    except ImportError:
        print(
            "pywebview is required for the VEGA UI. Run ./install.sh",
            file=sys.stderr,
        )
        return 1

    if not INDEX.is_file():
        print(f"Missing UI assets at {INDEX}", file=sys.stderr)
        return 1

    speech_cfg = service.config.raw.get("speech", {})
    speech = SpeechManager(
        mode=str(speech_cfg.get("input_mode", MODE_DICTATION)),
        model=str(speech_cfg.get("whisper_model", "mlx-community/whisper-large-v3-turbo")),
        language=str(speech_cfg.get("language", "auto")),
        max_seconds=float(speech_cfg.get("max_seconds", 15.0)),
        timeout_seconds=float(speech_cfg.get("timeout_seconds", 180.0)),
        config_path=CONFIG_PATH,
    )
    atexit.register(speech.shutdown)

    always_cfg = service.config.raw.get("always_listen", {})
    extended_cfg = service.config.raw.get("extended_voice", {}) or {}
    context_cfg = ContextConfig.from_mapping(service.config.raw.get("context", {}) or {})
    context_buffer = TemporalBuffer(context_cfg)
    service.attach_context(context_buffer)
    holder: dict[str, Any] = {"context_buffer": context_buffer, "always_result_seq": 0}
    api_holder: dict[str, Any] = {}

    def _store_always_result(payload: dict[str, Any]) -> None:
        holder["always_result_seq"] = int(holder.get("always_result_seq") or 0) + 1
        payload = dict(payload)
        payload["always_result_seq"] = holder["always_result_seq"]
        holder["always_result"] = payload

    def _on_always_command(command: str) -> None:
        from listen.logging_util import log_event

        api_obj = api_holder.get("api")
        execute_allowed = bool(getattr(api_obj, "_execute_pref", False))
        if api_obj is None or not hasattr(api_obj, "_mq"):
            _store_always_result(
                {
                    "state": "Error",
                    "transcript": command,
                    "result_text": "UI API not ready",
                    "from_always_listen": True,
                    "response_phase": "failed",
                    "response_show_answer": True,
                }
            )
            return
        enq = api_obj._mq.enqueue(
            str(command or "").strip(),
            execute_allowed=execute_allowed,
            source="user",
            kind="voice_command",
        )
        if not enq.get("ok"):
            log_event(
                "ui",
                "always.enqueue_rejected",
                level="WARNING",
                command_len=len(command or ""),
                code=enq.get("code"),
            )
            _store_always_result(
                {
                    "state": "Rejected",
                    "transcript": command,
                    "intent": None,
                    "model_score": None,
                    "result_text": str(enq.get("error") or "Queue rejected"),
                    "decide_ms": 0.0,
                    "tool_ms": 0.0,
                    "details_json": "-",
                    "response_phase": "idle",
                    "response_source": "none",
                    "response_text": str(enq.get("error") or ""),
                    "response_label": "",
                    "response_show_answer": True,
                    "route": "unknown",
                    "route_reason": enq.get("code") or "queue",
                    "from_always_listen": True,
                    "queued": False,
                    "ok": False,
                }
            )
            return
        log_event(
            "ui",
            "always.enqueued",
            level="INFO",
            command_len=len(command or ""),
            request_id=enq.get("request_id"),
            started=bool(enq.get("started")),
            pending=(enq.get("snapshot") or {}).get("pending_count"),
        )
        # Outcome is published asynchronously via _mq_on_outcome.

    def _on_always_state(payload: dict[str, Any]) -> None:
        # Intentionally no evaluate_js here. Listener threads + WKWebView
        # evaluate_js deadlocks Cocoa (beachball / unclosable window).
        # The Settings UI polls get_always_listen() while enabled.
        holder["always_state"] = payload

    always = AlwaysListenManager(
        locale=str(always_cfg.get("locale", "es_ES")),
        on_device=bool(always_cfg.get("on_device", False)),
        engine=str(always_cfg.get("engine", "apple")),
        whisper_model=str(speech_cfg.get("whisper_model", "mlx-community/whisper-large-v3-turbo")),
        whisper_language=str(speech_cfg.get("language", "auto")),
        silence_seconds=float(always_cfg.get("silence_seconds", 1.0)),
        cooldown_seconds=float(always_cfg.get("cooldown_seconds", 1.25)),
        min_chars=int(always_cfg.get("min_chars", 2)),
        config_path=CONFIG_PATH,
        on_command=_on_always_command,
        on_state=_on_always_state,
        context_buffer=context_buffer,
        extended_max_seconds=float(extended_cfg.get("max_seconds", 180.0)),
        extended_max_chars=int(extended_cfg.get("max_chars", 8000)),
        extended_inactivity_seconds=float(extended_cfg.get("inactivity_seconds", 45.0)),
    )
    atexit.register(always.shutdown)

    ui_prefs = prefs_from_ui_mapping(service.config.ui)
    start_companion = ui_prefs["mode"] == MODE_COMPANION
    if start_companion:
        width = int(COMPANION_WIDTH)
        height = int(COMPANION_HEIGHT)
        min_size = COMPANION_MIN_SIZE
    else:
        width = int(ui_prefs["interaction_width"])
        height = int(ui_prefs["interaction_height"])
        min_size = INTERACTION_MIN_SIZE
    on_top = bool(ui_prefs["always_on_top"])
    start_x = ui_prefs["companion_x"] if start_companion else ui_prefs["interaction_x"]
    start_y = ui_prefs["companion_y"] if start_companion else ui_prefs["interaction_y"]

    api = VegaApi(
        service,
        speech,
        always,
        holder,
        context_buffer=context_buffer,
        config_path=CONFIG_PATH,
    )
    api_holder["api"] = api

    entry = str(INDEX.resolve())

    window_kwargs: dict[str, Any] = {
        "title": "VEGA",
        "url": entry,
        "js_api": api,
        "width": width,
        "height": height,
        "min_size": min_size,
        "resizable": True,
        "on_top": on_top,
        "text_select": True,
        "confirm_close": False,
        "background_color": "#f4f8fb",
        "transparent": True,
        "vibrancy": True,
        "shadow": True,
    }
    if start_x is not None and start_y is not None:
        window_kwargs["x"] = int(start_x)
        window_kwargs["y"] = int(start_y)

    window = webview.create_window(**window_kwargs)
    holder["window"] = window

    if start_companion:

        def _apply_start_companion_chrome(*_args: Any) -> None:
            api._apply_companion_chrome(True)

        try:
            window.events.shown += _apply_start_companion_chrome
        except Exception:  # noqa: BLE001
            pass

    def _on_closing() -> bool:
        # Always allow close. Never trap the operator behind Always Listening.
        try:
            always.shutdown()
        except Exception:
            pass
        try:
            speech.shutdown()
        except Exception:
            pass
        return True

    try:
        window.events.closing += _on_closing
    except Exception:  # noqa: BLE001
        pass

    def _install_menu_bar() -> None:
        try:
            import AppKit
            from Foundation import NSObject, NSThread
        except Exception:
            return

        if not NSThread.isMainThread():
            raise RuntimeError("menu bar must be installed on the main thread")

        # pywebview owns NSApp; do not create status items before start()/loaded.
        app = AppKit.NSApplication.sharedApplication()
        try:
            app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular)
        except Exception:
            pass

        status = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(
            AppKit.NSVariableStatusItemLength
        )
        button = status.button()
        if button is not None:
            assets = Path(__file__).resolve().parent / "ui_assets"
            mark = assets / "vega-mark-template.png"
            img = None
            if mark.is_file():
                img = AppKit.NSImage.alloc().initWithContentsOfFile_(str(mark))
            if img is not None:
                try:
                    img.setTemplate_(True)
                except Exception:
                    pass
                img.setSize_((18.0, 18.0))
                button.setImage_(img)
                try:
                    button.setTitle_("")
                except Exception:
                    pass
            else:
                button.setTitle_("VEGA")
            button.setToolTip_(f"Project VEGA {format_version()}")

        def _action_open(_sender):
            api.show_window()

        def _action_quit(_sender):
            always.shutdown()
            speech.shutdown()
            try:
                window.destroy()
            except Exception:
                pass
            AppKit.NSApp.terminate_(None)

        menu = AppKit.NSMenu.alloc().init()
        # Retain NSObject targets. Callbacks live on the Target class list
        # (PyObjC drops arbitrary Python attrs on NSObject instances).
        targets: list[Any] = holder.setdefault("menu_targets", [])
        targets.clear()
        Target = _vega_menu_target_class()
        Target._callbacks = []

        def add_item(title: str, action, *, state: int | None = None):
            from Foundation import NSNumber

            it = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                title, None, ""
            )
            target = Target.alloc().init()
            idx = len(Target._callbacks)
            Target._callbacks.append(action)
            targets.append(target)
            it.setRepresentedObject_(NSNumber.numberWithInteger_(idx))
            it.setTarget_(target)
            it.setAction_("act:")
            if state is not None:
                it.setState_(state)
            menu.addItem_(it)
            return it

        def _refresh_listen_item() -> None:
            item = holder.get("listen_menu_item")
            if item is None:
                return
            on = bool(getattr(always, "enabled", False))
            item.setTitle_("Always Listening")
            item.setState_(
                AppKit.NSControlStateValueOn if on else AppKit.NSControlStateValueOff
            )

        def _action_listen_toggle(_sender):
            # Never block the menu-bar / main thread on TCC.
            want = not bool(getattr(always, "enabled", False))

            def _bg() -> None:
                try:
                    always.set_enabled(want)
                except Exception as exc:  # noqa: BLE001
                    print(f"Always Listening failed: {exc}", file=sys.stderr)
                def _ui() -> None:
                    _refresh_listen_item()
                try:
                    Installer = _vega_main_installer_class()
                    installer = Installer.alloc().init()
                    Installer._callbacks[id(installer)] = _ui
                    holder["_listen_refresh"] = installer
                    installer.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "run:", None, False
                    )
                except Exception:
                    _ui()

            threading.Thread(
                target=_bg, name="vega-menu-listen-toggle", daemon=True
            ).start()

        add_item("Open VEGA", _action_open)
        listen_state = (
            AppKit.NSControlStateValueOn
            if bool(getattr(always, "enabled", False))
            else AppKit.NSControlStateValueOff
        )
        listen_item = add_item(
            "Always Listening", _action_listen_toggle, state=listen_state
        )
        holder["listen_menu_item"] = listen_item
        menu.addItem_(AppKit.NSMenuItem.separatorItem())

        def _action_new_conversation(_sender):
            try:
                api.new_conversation()
            except Exception as exc:  # noqa: BLE001
                print(f"New Conversation failed: {exc}", file=sys.stderr)

        add_item("New Conversation", _action_new_conversation)
        menu.addItem_(AppKit.NSMenuItem.separatorItem())

        def _action_logs(_sender):
            import subprocess
            from listen.logging_util import log_dir

            subprocess.Popen(["open", str(log_dir())])

        add_item("Open Logs", _action_logs)
        add_item("Quit VEGA", _action_quit)
        status.setMenu_(menu)
        holder["status_item"] = status
        holder["menu"] = menu

    # IMPORTANT: never touch NSStatusBar / AppKit GUI before Cocoa is up.
    # Calling NSStatusBar before webview.start() aborts with:
    #   Assertion failed: (CGAtomicGet(&is_initialized)), function CGSConnectionByID
    menu_installed = {"done": False}

    def _install_menu_bar_safe(_arg=None) -> None:
        if menu_installed["done"]:
            return

        def _run() -> None:
            if menu_installed["done"]:
                return
            try:
                _install_menu_bar()
                menu_installed["done"] = True
            except Exception as exc:  # noqa: BLE001
                print(f"Menu bar unavailable: {exc}", file=sys.stderr)

        # pywebview may fire loaded/shown off the Cocoa main thread.
        try:
            Installer = _vega_main_installer_class()
            installer = Installer.alloc().init()
            Installer._callbacks[id(installer)] = _run
            holder["_menu_installer"] = installer
            installer.performSelectorOnMainThread_withObject_waitUntilDone_(
                "run:",
                None,
                False,
            )
        except Exception as exc:  # noqa: BLE001
            from listen.logging_util import log_event

            log_event("ui", "menu.install_schedule_failed", level="WARNING", error=str(exc))
            # Last resort only if already on main; otherwise skip (never touch AppKit off-main).
            try:
                from Foundation import NSThread

                if NSThread.isMainThread():
                    _run()
            except Exception:
                pass

    # Install from window lifecycle callbacks (GUI/main thread), never before start().
    try:
        window.events.loaded += _install_menu_bar_safe
    except Exception:  # noqa: BLE001
        pass
    try:
        window.events.shown += _install_menu_bar_safe
    except Exception:  # noqa: BLE001
        pass

    def _tune_glass(*_args: Any) -> None:
        native = getattr(window, "native", None)
        if native is None:
            return

        def _apply() -> None:
            try:
                import AppKit

                native.setTitle_("VEGA")
                native.setTitlebarAppearsTransparent_(True)
                native.setTitleVisibility_(AppKit.NSWindowTitleHidden)
                try:
                    native.setAppearance_(
                        AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameAqua)
                    )
                except Exception:
                    pass
                mask = int(native.styleMask())
                mask |= int(AppKit.NSWindowStyleMaskFullSizeContentView)
                native.setStyleMask_(mask)
                content = native.contentView()
                views = list(content.subviews()) if content is not None else []
                for view in views:
                    if view.className() == "NSVisualEffectView":
                        view.setMaterial_(AppKit.NSVisualEffectMaterialPopover)
                        view.setBlendingMode_(AppKit.NSVisualEffectBlendingModeBehindWindow)
                        view.setState_(AppKit.NSVisualEffectStateActive)
            except Exception:
                pass

        try:
            from PyObjCTools import AppHelper

            AppHelper.callAfter(_apply)
        except Exception:
            _apply()

    try:
        window.events.shown += _tune_glass
    except Exception:  # noqa: BLE001
        pass

    from listen.logging_util import log_event
    log_event("ui", "app.started", level="INFO", version=__version__)


    webview.start(debug=False)
    speech.shutdown()
    return 0
