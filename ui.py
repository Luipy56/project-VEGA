"""Native macOS liquid-glass UI for project-VEGA (pywebview + WKWebView).

Uses system vibrancy (NSVisualEffectView) for real backdrop blur. HTML/CSS
provides frosted panels and edge lighting inspired by raro42/mac-stats (MIT).
CommandService / Ollaya / tools stay in Python. Optional MLX Whisper runs only
in an isolated short-lived subprocess via SpeechManager.
"""

from __future__ import annotations

import atexit
import json
import sys
import threading
from pathlib import Path
from typing import Any

from main import CommandService
from version import __version__, format_version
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
    update_vema_toml,
)
from context.agent_local_orchestrate import clear_agent_local_conversation
from context.pydantic_ai_backend import (
    active_pydantic_conversation_id,
    reset_pydantic_ai_session,
)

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
            clear_agent_local_conversation()
        except Exception:
            pass
        clear_orchestration_conversation()
        return {
            "ok": True,
            "conversation_id": active_pydantic_conversation_id(),
        }

    def submit(self, text: str, execute: bool) -> dict[str, Any]:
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
                "details_json": "—",
            }

        from listen.logging_util import log_event

        # Manual Run: wake optional. Strip VEGA/JARVIS when present; otherwise
        # route the full line (LLM-first). Always Listening still requires wake
        # before it calls process_text.
        wake = extract_command(text)
        if wake.reason in {"wake_only", "too_short", "empty"}:
            reason = {
                "wake_only": "Wake word only — add a command after VEGA or JARVIS.",
                "too_short": "Command after the wake word is too short.",
                "empty": "Empty input",
            }.get(wake.reason, "Wake word only — add a command.")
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
                "details_json": "—",
                "response_phase": "idle",
                "response_source": "none",
                "response_text": "",
                "response_label": "",
                "response_show_answer": False,
                "route": "unknown",
                "route_reason": wake.reason,
            }

        command = wake.command if wake.activated and wake.command else text

        with self._lock:
            handle = self.service.begin_request(execute_allowed=bool(execute))
            if handle is None:
                return {
                    "state": "Error",
                    "transcript": text,
                    "intent": None,
                    "model_score": None,
                    "result_text": "Another request is active",
                    "decide_ms": 0.0,
                    "tool_ms": 0.0,
                    "details_json": "—",
                }
            self._active_handle = handle

        try:
            log_event(
                "ui",
                "interaction.started",
                level="INFO",
                interaction_id=getattr(handle, "interaction_id", None) or None,
                request_id=handle.request_id,
                source="typed",
                command_len=len(command),
            )
            outcome = self.service.process_text(
                command,
                handle,
                execute_now=lambda: bool(execute),
            )
            # Fill temporal buffer from typed wakes (except pure context asks)
            # so "what were we talking about?" works without Always Listening.
            if not is_context_query(command) and getattr(outcome, "intent", None) != CONTEXT_INTENT:
                self.service.note_user_utterance(command, engine="typed")
            buf = self.context
            log_event(
                "ui",
                "ui.outcome",
                level="INFO",
                state=str(getattr(outcome, "state", "") or ""),
                intent=getattr(outcome, "intent", None),
                route=getattr(outcome, "route", None),
                route_reason=getattr(outcome, "route_reason", None),
                command_len=len(command),
                result_len=len(str(getattr(outcome, "result_text", "") or "")),
                context_enabled=bool(getattr(getattr(buf, "config", None), "enabled", False)),
                buffer_fragments=len(buf) if buf is not None else 0,
                request_id=handle.request_id,
                interaction_id=getattr(handle, "interaction_id", None) or None,
            )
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
                context_enabled=bool(getattr(getattr(buf, "config", None), "enabled", False)),
                buffer_fragments=len(buf) if buf is not None else 0,
                request_id=handle.request_id,
                interaction_id=getattr(handle, "interaction_id", None) or None,
            )
            return self._serialize_outcome(outcome, request_id=handle.request_id)
        except Exception as exc:  # noqa: BLE001
            return {
                "state": "Error",
                "transcript": text,
                "intent": None,
                "model_score": None,
                "result_text": str(exc),
                "decide_ms": 0.0,
                "tool_ms": 0.0,
                "details_json": str(exc),
                "request_id": handle.request_id,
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

    def cancel(self) -> dict[str, str]:
        # Cancel active classify and any Whisper work.
        self.service.cancel()
        self.speech.cancel()
        self.service.clear_orch_progress()
        with self._lock:
            handle = self._active_handle
            if handle is not None:
                self.service.clear_active(handle)
                self._active_handle = None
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
        generative_model = ""
        if panel.source == "qwen":
            generative_model = str(ctx_raw.get("ollama_model") or "").strip()
        elif panel.source == "maestro":
            generative_model = str(
                vema_raw.get("ollama_model") or ctx_raw.get("ollama_model") or ""
            ).strip()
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
        return self.get_context_settings()

    def get_vema_settings(self) -> dict[str, Any]:
        raw = self.service.config.raw.get("vema", {}) or {}
        cfg = VemaConfig.from_mapping(raw)
        return {
            "enabled": bool(cfg.enabled),
            "dry_run": bool(cfg.dry_run),
            "ollama_model": str(cfg.ollama_model),
            "transport": str(cfg.transport),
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

            gate = get_listening_gate().snapshot()
            turn_open = bool(gate.get("turn_open") or gate.get("active"))
        except Exception:
            turn_open = False
        speaking = bool(snap.get("speaking"))
        queued = int(snap.get("queued") or 0)
        # Keep Speaking geometry for the whole assistant turn (incl. gaps
        # between sentence chunks), not only while `say` holds the process.
        active = bool(snap.get("active")) or (enabled and turn_open)
        return {
            "enabled": enabled,
            "speaking": speaking,
            "queued": queued,
            "turn_open": turn_open,
            "active": active,
            "speaking_playback": bool(enabled and active),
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
        handle = service.begin_request(execute_allowed=execute_allowed)
        if handle is None:
            # A hung LLM / prior wake can leave service._active stuck. Voice
            # should preempt: cancel, clear, then take the new command.
            log_event(
                "ui",
                "always.command_busy",
                level="WARNING",
                command_len=len(command or ""),
            )
            try:
                service.cancel()
                if api_obj is not None:
                    with api_obj._lock:
                        stuck = api_obj._active_handle
                        if stuck is not None:
                            service.clear_active(stuck)
                            api_obj._active_handle = None
                else:
                    # Best-effort: cancel marks the handle; force clear via cancel path.
                    service.cancel()
            except Exception as exc:  # noqa: BLE001
                log_event(
                    "ui",
                    "always.preempt_failed",
                    level="ERROR",
                    error=str(exc),
                )
            handle = service.begin_request(execute_allowed=execute_allowed)
            if handle is None:
                # Still blocked — surface feedback instead of silent drop.
                _store_always_result(
                    {
                        "state": "Rejected",
                        "transcript": command,
                        "intent": None,
                        "model_score": None,
                        "result_text": "VEGA is still answering the previous request. Say VEGA again in a moment.",
                        "decide_ms": 0.0,
                        "tool_ms": 0.0,
                        "details_json": "—",
                        "response_phase": "idle",
                        "response_source": "none",
                        "response_text": "",
                        "response_label": "",
                        "response_show_answer": False,
                        "route": "unknown",
                        "route_reason": "busy",
                        "from_always_listen": True,
                    }
                )
                return
            log_event(
                "ui",
                "always.command_preempted",
                level="INFO",
                command_len=len(command or ""),
                request_id=handle.request_id,
            )
        try:
            outcome = service.process_text(
                command,
                handle,
                execute_now=lambda: bool(getattr(api_obj, "_execute_pref", False)),
            )
            payload = (
                api_obj._serialize_outcome(outcome, request_id=handle.request_id)
                if api_obj
                else None
            )
            if payload is not None and not handle.cancelled:
                payload["from_always_listen"] = True
                _store_always_result(payload)
                log_event(
                    "ui",
                    "always.command_done",
                    level="INFO",
                    state=str(payload.get("state") or ""),
                    intent=payload.get("intent"),
                    route=payload.get("route"),
                    route_reason=payload.get("route_reason"),
                    command_len=len(command or ""),
                    request_id=handle.request_id,
                    interaction_id=getattr(handle, "interaction_id", None) or None,
                    always_result_seq=holder.get("always_result_seq"),
                )
        except Exception as exc:  # noqa: BLE001
            print(f"Always Listening command failed: {exc}", file=sys.stderr)
            log_event(
                "ui",
                "always.command_failed",
                level="ERROR",
                error=str(exc),
                command_len=len(command or ""),
            )
        finally:
            service.clear_active(handle)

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

    width = int(service.config.ui.get("window_width", 480))
    height = int(service.config.ui.get("window_height", 580))
    on_top = bool(service.config.ui.get("always_on_top", False))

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

    window = webview.create_window(
        title=f"VEGA {format_version()}",
        url=entry,
        js_api=api,
        width=width,
        height=height,
        min_size=(420, 480),
        resizable=True,
        on_top=on_top,
        text_select=True,
        confirm_close=False,
        background_color="#1c1c1e",
        transparent=True,
        vibrancy=True,
        shadow=True,
    )
    holder["window"] = window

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

    from listen.logging_util import log_event
    log_event("ui", "app.started", level="INFO", version=__version__)
    webview.start(debug=False)
    speech.shutdown()
    return 0
