#!/usr/bin/env python3
"""project-VEGA PoC — bootstrap, command lifecycle, CLI modes.

Input is text (typed or inserted by macOS Dictation). Classification and
tools are unchanged; no in-app speech recognition.
"""

from __future__ import annotations

from version import __version__, format_version

import argparse
import json
import sys
import threading
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from context.intent_route import (
    GENERAL_INTENT,
    ROUTE_LLM,
    ROUTE_UNKNOWN,
    TopLevelRoute,
    route_request,
)
from context.maestro_client import VemaConfig, maestro_client_from_mapping
from context.orchestrate import record_vega_turn
from context.agent_local_orchestrate import dispatch_orchestrate
from context.interaction import begin_interaction, mark_interaction_cancelled
from context.retrieve import DEFAULT_ESTIMATED_CHARS_PER_TOKEN
from context.router import (
    VEMA_INTENT,
    answer_vema_query,
    is_context_query,
    is_vema_query,
    ollama_client_from_mapping,
)
from context.vema_sanitize import ollama_client_for_vema
from decision import OllayaClient, load_intents
from response_panel import estimate_tokens
from tools import dispatch

ROOT = Path(__file__).resolve().parent


@dataclass
class AppConfig:
    raw: dict[str, Any]

    @property
    def ollaya(self) -> dict[str, Any]:
        return self.raw["ollaya"]

    @property
    def volume_step(self) -> int:
        return int(self.raw.get("volume", {}).get("step_percent", 10))

    @property
    def ui(self) -> dict[str, Any]:
        return self.raw.get("ui", {})


def _deep_merge(base: dict, overlay: dict) -> dict:
    """Recursively merge overlay into base (dicts only; overlay wins)."""
    out = dict(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(path: Path | None = None) -> AppConfig:
    cfg_path = path or (ROOT / "config.toml")
    with cfg_path.open("rb") as f:
        data = tomllib.load(f)
    # Optional local secrets/overrides (gitignored), e.g. [vema] token.
    # Under VEGA_TEST_MODE, skip local merge so developer TTS/VEMA prefs cannot
    # contaminate unit tests (ListeningGate / live Qwen3 worker side effects).
    import os

    test_mode = (os.environ.get("VEGA_TEST_MODE") or "").strip().casefold() in {
        "1",
        "true",
        "yes",
        "on",
    }
    local_path = cfg_path.with_name("config.local.toml")
    if local_path.is_file() and not test_mode:
        try:
            with local_path.open("rb") as f:
                local = tomllib.load(f)
            if isinstance(local, dict) and local:
                data = _deep_merge(data, local)
        except Exception:
            pass
    return AppConfig(data)


@dataclass
class CommandOutcome:
    state: str  # Preview | Rejected | Completed | Error | Cancelled
    transcript: str
    intent: str | None
    model_score: float | None
    confidence: float | None
    result_text: str
    decide_ms: float = 0.0
    stt_ms: float = 0.0
    tool_ms: float = 0.0
    server_eval_ms: float | None = None
    raw_decision: dict[str, Any] | None = None
    executed: bool = False
    route: str | None = None
    route_confidence: float | None = None
    route_reason: str = ""
    # Orchestration diagnostics (FEAT 2505/2508) — never include buffer/prompt text.
    orch_iterations: int | None = None
    orch_status: str | None = None
    orch_phases: tuple[str, ...] = ()
    orch_context_chars: int | None = None
    orch_estimated_tokens: int | None = None
    orch_reason: str | None = None
    orch_prompt_version: str | None = None


@dataclass
class RequestHandle:
    request_id: int
    execute_allowed: bool
    cancelled: bool = False
    interaction_id: str = ""


class CommandService:
    """Shared text-command path (typed or Dictation) with cancel and preview semantics."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.catalogue = load_intents(ROOT / "intents.json")
        temp = float(
            config.ollaya.get(
                "score_temperature",
                self.catalogue.get("score_temperature", 1.0),
            )
        )
        self.catalogue = {**self.catalogue, "score_temperature": temp}
        self.client = OllayaClient(
            base_url=config.ollaya["base_url"],
            model=config.ollaya["model"],
            timeout_seconds=float(config.ollaya.get("timeout_seconds", 30)),
            acceptance_threshold=float(config.ollaya.get("acceptance_threshold", 0.80)),
            catalogue=self.catalogue,
        )
        self._lock = threading.Lock()
        self._active: RequestHandle | None = None
        self._next_id = 1
        # New-window intents false-accept open/focus paraphrases and cross-app
        # "new window" requests at score≥threshold. Preview-only until Phase 3.
        self.preview_only_intents: set[str] = {"terminal_new_window", "chrome_new_window"}
        # Phase 2B/2C: shared TemporalBuffer + lazy Ollama / Maestro (UI attach).
        self.context_buffer: Any = None
        self._ollama_client: Any = None
        self._maestro_client: Any = None
        self._vema_sanitize_client: Any = None
        # FEAT 2505: thread-safe orchestration progress for Response Panel poll.
        self._orch_progress_lock = threading.Lock()
        self._orch_progress: dict[str, Any] = {
            "active": False,
            "phase": None,
            "iteration": 0,
            "request_id": None,
        }

    def set_orch_progress(
        self,
        phase: str | None,
        iteration: int = 0,
        *,
        active: bool = True,
        request_id: int | None = None,
    ) -> None:
        with self._orch_progress_lock:
            self._orch_progress = {
                "active": bool(active),
                "phase": phase,
                "iteration": int(iteration),
                "request_id": request_id
                if request_id is not None
                else self._orch_progress.get("request_id"),
            }

    def clear_orch_progress(self) -> None:
        with self._orch_progress_lock:
            self._orch_progress = {
                "active": False,
                "phase": None,
                "iteration": 0,
                "request_id": None,
            }
        try:
            from context.response_events import end_stream

            end_stream(active=False)
        except Exception:
            pass

    def get_orch_progress(self) -> dict[str, Any]:
        with self._orch_progress_lock:
            snap = dict(self._orch_progress)
        try:
            from context.response_events import get_stream_snapshot

            stream = get_stream_snapshot()
        except Exception:
            stream = {}
        if stream.get("active") or stream.get("streamed_text") or stream.get("ack"):
            phase = stream.get("phase") or snap.get("phase")
            snap.update(
                {
                    "phase": phase,
                    "streamed_text": stream.get("streamed_text") or "",
                    "ack": stream.get("ack") or "",
                    "text": stream.get("text")
                    or stream.get("streamed_text")
                    or stream.get("ack")
                    or "",
                    "tool": stream.get("tool") or "",
                    "tool_status": stream.get("tool_status") or "",
                    "tool_state": stream.get("tool_state") or "",
                    "conversation_id": stream.get("conversation_id") or "",
                    "turn_id": stream.get("turn_id") or "",
                    "epoch": stream.get("epoch"),
                    "ttft_ms": stream.get("ttft_ms"),
                    "active": bool(stream.get("active") or snap.get("active")),
                }
            )
        return snap

    def attach_context(
        self,
        buffer: Any,
        *,
        ollama_client: Any = None,
        maestro_client: Any = None,
        vema_sanitize_client: Any = None,
    ) -> None:
        """Wire temporal context + optional VEMA clients for allowlist routing."""
        self.context_buffer = buffer
        self._ollama_client = ollama_client
        if maestro_client is not None:
            self._maestro_client = maestro_client
        if vema_sanitize_client is not None:
            self._vema_sanitize_client = vema_sanitize_client

    def _ollama(self) -> Any:
        if self._ollama_client is not None:
            return self._ollama_client
        raw = self.config.raw.get("context", {}) or {}
        self._ollama_client = ollama_client_from_mapping(raw)
        return self._ollama_client

    def _maestro(self) -> Any:
        if self._maestro_client is not None:
            return self._maestro_client
        raw = self.config.raw.get("vema", {}) or {}
        self._maestro_client = maestro_client_from_mapping(raw)
        return self._maestro_client

    def _vema_sanitize(self) -> Any:
        if self._vema_sanitize_client is not None:
            return self._vema_sanitize_client
        self._vema_sanitize_client = ollama_client_for_vema(
            self.config.raw.get("vema", {}) or {},
            self.config.raw.get("context", {}) or {},
        )
        return self._vema_sanitize_client

    def _with_route(
        self,
        outcome: CommandOutcome,
        top: TopLevelRoute | None,
    ) -> CommandOutcome:
        if top is None:
            return outcome
        outcome.route = top.route
        outcome.route_confidence = top.confidence
        outcome.route_reason = top.reason
        return outcome

    def _context_outcome(
        self,
        text: str,
        *,
        decide_ms: float = 0.0,
        server_eval_ms: float | None = None,
        raw_decision: dict[str, Any] | None = None,
        top: TopLevelRoute | None = None,
    ) -> CommandOutcome | None:
        """Legacy allowlist entry → same orchestration engine as ``llm``.

        Returns None when the text is not a context allowlist hit (caller keeps
        the normal Laya Rejected path). Never dispatches tools.
        """
        if not is_context_query(text):
            return None
        return self._general_outcome(
            text,
            decide_ms=decide_ms,
            server_eval_ms=server_eval_ms,
            raw_decision=raw_decision,
            top=top,
        )

    def _orch_meta(self, routed: Any) -> dict[str, Any]:
        """Build CommandOutcome orch fields; never copy prompt/buffer text."""
        ctx_chars = len(getattr(routed, "prompt_context", "") or "")
        cpt = DEFAULT_ESTIMATED_CHARS_PER_TOKEN
        buf = self.context_buffer
        if buf is not None:
            try:
                cpt = int(buf.config.estimated_chars_per_token)
            except Exception:  # noqa: BLE001
                cpt = DEFAULT_ESTIMATED_CHARS_PER_TOKEN
        return {
            "orch_iterations": int(getattr(routed, "iterations", 0) or 0),
            "orch_status": getattr(routed, "status", None),
            "orch_phases": tuple(getattr(routed, "phases", ()) or ()),
            "orch_context_chars": ctx_chars,
            "orch_estimated_tokens": estimate_tokens(ctx_chars, chars_per_token=cpt),
            "orch_reason": getattr(routed, "reason", None),
            "orch_prompt_version": getattr(routed, "prompt_version", None),
        }

    def _general_outcome(
        self,
        text: str,
        *,
        decide_ms: float = 0.0,
        server_eval_ms: float | None = None,
        raw_decision: dict[str, Any] | None = None,
        top: TopLevelRoute | None = None,
    ) -> CommandOutcome:
        """Bounded orchestration path (≤3 structured Qwen calls). Never tools."""
        with self._lock:
            req_id = self._active.request_id if self._active is not None else None

        def _on_phase(name: str, calls: int) -> None:
            self.set_orch_progress(name, calls, active=True, request_id=req_id)

        self.set_orch_progress("thinking", 0, active=True, request_id=req_id)
        with self._lock:
            active_handle = self._active

        def _cancel_requested() -> bool:
            return bool(active_handle is not None and active_handle.cancelled)

        try:
            routed = dispatch_orchestrate(
                self.context_buffer,
                text,
                client=self._ollama(),
                on_phase=_on_phase,
                prompt_config=getattr(self.config, "raw", None),
                project_root=ROOT,
                cancel_event=_cancel_requested,
            )
        finally:
            self.clear_orch_progress()

        meta = self._orch_meta(routed)
        if not routed.ok:
            return self._with_route(
                CommandOutcome(
                    "Rejected",
                    text,
                    GENERAL_INTENT,
                    None,
                    None,
                    routed.reason,
                    decide_ms=decide_ms,
                    tool_ms=routed.elapsed_ms,
                    server_eval_ms=server_eval_ms,
                    raw_decision=raw_decision,
                    executed=False,
                    **meta,
                ),
                top,
            )
        # Only final validated answer / safe fallback — never need_more drafts.
        return self._with_route(
            CommandOutcome(
                "Completed",
                text,
                GENERAL_INTENT,
                None,
                None,
                routed.text,
                decide_ms=decide_ms,
                tool_ms=routed.elapsed_ms,
                server_eval_ms=server_eval_ms,
                raw_decision=raw_decision,
                executed=False,
                **meta,
            ),
            top,
        )

    def _vema_outcome(
        self,
        text: str,
        *,
        decide_ms: float = 0.0,
        server_eval_ms: float | None = None,
        raw_decision: dict[str, Any] | None = None,
        top: TopLevelRoute | None = None,
    ) -> CommandOutcome | None:
        """If allowlisted Maestro-delegation wake, sanitize → semantic Maestro work().

        Returns None when not a VEMA allowlist hit. Never dispatches local tools.
        """
        if not is_vema_query(text):
            return None
        vema_raw = self.config.raw.get("vema", {}) or {}
        context_raw = self.config.raw.get("context", {}) or {}
        cfg = VemaConfig.from_mapping(vema_raw)
        iid = ""
        with self._lock:
            if self._active is not None:
                iid = getattr(self._active, "interaction_id", "") or ""
        execute_allowed = False
        with self._lock:
            if self._active is not None:
                execute_allowed = bool(
                    getattr(self._active, "execute_allowed", False)
                )
        answer_vema_query._execute_allowed = execute_allowed  # type: ignore[attr-defined]
        try:
            routed = answer_vema_query(
                text,
                vema_config=cfg,
                maestro=self._maestro() if cfg.enabled else None,
                sanitize_client=self._vema_sanitize() if cfg.enabled else None,
                buffer=self.context_buffer,
                vema_raw=vema_raw,
                context_raw=context_raw,
                interaction_id=iid,
            )
        finally:
            try:
                delattr(answer_vema_query, "_execute_allowed")
            except Exception:
                pass
        try:
            from context.vema_speech import speak_vema_host_text

            speak_vema_host_text(
                str(getattr(routed, "text", "") or ""),
                prompt_config=getattr(self.config, "raw", None),
                user_text=text,
            )
        except Exception:
            pass
        if not routed.matched:
            return None
        state = (getattr(routed, "outcome_state", None) or "").strip()
        if not state:
            state = "Completed" if routed.ok else "Rejected"
        # Never treat bare timeout as Completed; keep Timeout/Error/Rejected.
        result_text = routed.text or routed.reason
        record_vega_turn(
            text,
            result_text,
            kind="vema",
            maestro_request_id=getattr(routed, "task_id", "") or "",
            session_ref=getattr(routed, "session_ref", "") or "",
            operation="work",
            status=(getattr(routed, "phase", None) or state or "").lower(),
            interaction_id=getattr(routed, "interaction_id", "") or iid,
            client_request_id=getattr(routed, "client_request_id", "") or "",
        )
        return self._with_route(
            CommandOutcome(
                state,
                text,
                VEMA_INTENT,
                None,
                None,
                result_text,
                decide_ms=decide_ms,
                tool_ms=routed.elapsed_ms,
                server_eval_ms=server_eval_ms,
                raw_decision=raw_decision,
                executed=False,
            ),
            top,
        )
    def note_user_utterance(self, text: str, *, engine: str = "typed") -> None:
        """Record a finalized user line into the temporal buffer when enabled.

        Used by typed Run (and similar) so the temporal buffer gets ambient lines
        without Always Listening. Never records model replies. Skips silently
        when buffer is missing/disabled.
        """
        buf = self.context_buffer
        if buf is None:
            return
        cleaned = (text or "").strip()
        if not cleaned:
            return
        try:
            buf.append(cleaned, engine=engine)
        except Exception:
            return

    def begin_request(self, execute_allowed: bool) -> RequestHandle | None:
        with self._lock:
            if self._active is not None and not self._active.cancelled:
                return None
            # Drop a cancelled leftover so voice/typed wakes are not blocked forever.
            if self._active is not None and self._active.cancelled:
                self._active = None
            handle = RequestHandle(
                request_id=self._next_id,
                execute_allowed=execute_allowed,
                interaction_id=begin_interaction(source="command"),
            )
            self._next_id += 1
            self._active = handle
            return handle

    def cancel(self) -> None:
        with self._lock:
            if self._active is not None:
                self._active.cancelled = True
                if getattr(self._active, "interaction_id", ""):
                    mark_interaction_cancelled(self._active.interaction_id)
        try:
            from context.tts_local import reset_tts

            reset_tts(reason="cancel")
        except Exception:
            pass

    def clear_active(self, handle: RequestHandle) -> None:
        with self._lock:
            if self._active is handle:
                self._active = None

    def is_cancelled(self, handle: RequestHandle) -> bool:
        return handle.cancelled

    def process_text(
        self,
        text: str,
        handle: RequestHandle,
        execute_now: Callable[[], bool],
    ) -> CommandOutcome:
        if handle.cancelled:
            return CommandOutcome("Cancelled", text, None, None, None, "Cancelled before decision")

        decision = self.client.decide(text)
        if handle.cancelled:
            return CommandOutcome(
                "Cancelled",
                text,
                decision.intent,
                decision.model_score,
                decision.confidence,
                "Cancelled after decision",
                decide_ms=decision.decide_ms,
                server_eval_ms=decision.server_eval_ms,
                raw_decision=decision.raw,
            )

        if decision.status == "error":
            top_err = route_request(
                text,
                laya_accepted=False,
                laya_intent=decision.intent,
                laya_score=decision.model_score,
                laya_reason=decision.reason,
            )
            return self._with_route(
                CommandOutcome(
                    "Error",
                    text,
                    decision.intent,
                    decision.model_score,
                    decision.confidence,
                    decision.reason,
                    decide_ms=decision.decide_ms,
                    server_eval_ms=decision.server_eval_ms,
                    raw_decision=decision.raw,
                ),
                top_err,
            )

        if decision.status != "accepted" or decision.intent is None:
            # LLM-first after conservative Laya: miss → llm (VEMA allowlist first).
            # llm → bounded orchestration (hybrid retrieve + ≤3 structured calls).
            top = route_request(
                text,
                laya_accepted=False,
                laya_intent=decision.intent,
                laya_score=decision.model_score,
                laya_reason=decision.reason,
            )
            vema = self._vema_outcome(
                text,
                decide_ms=decision.decide_ms,
                server_eval_ms=decision.server_eval_ms,
                raw_decision=decision.raw,
                top=top,
            )
            if vema is not None:
                return vema
            if top.route == ROUTE_LLM:
                return self._general_outcome(
                    text,
                    decide_ms=decision.decide_ms,
                    server_eval_ms=decision.server_eval_ms,
                    raw_decision=decision.raw,
                    top=top,
                )
            return self._with_route(
                CommandOutcome(
                    "Rejected",
                    text,
                    decision.intent,
                    decision.model_score,
                    decision.confidence,
                    decision.reason,
                    decide_ms=decision.decide_ms,
                    server_eval_ms=decision.server_eval_ms,
                    raw_decision=decision.raw,
                ),
                TopLevelRoute(
                    route=ROUTE_UNKNOWN,
                    confidence=top.confidence,
                    reason=top.reason,
                ),
            )

        intent = decision.intent
        top_tool = route_request(
            text,
            laya_accepted=True,
            laya_intent=intent,
            laya_score=decision.model_score,
            laya_reason=decision.reason,
        )
        if intent in self.preview_only_intents:
            return self._with_route(
                CommandOutcome(
                    "Preview",
                    text,
                    intent,
                    decision.model_score,
                    decision.confidence,
                    f"{intent} is preview-only (unreliable on this machine)",
                    decide_ms=decision.decide_ms,
                    server_eval_ms=decision.server_eval_ms,
                    raw_decision=decision.raw,
                ),
                top_tool,
            )

        # Snapshot at submit + live check immediately before dispatch.
        if handle.cancelled or not handle.execute_allowed or not execute_now():
            return self._with_route(
                CommandOutcome(
                    "Preview",
                    text,
                    intent,
                    decision.model_score,
                    decision.confidence,
                    f"Would run {intent} (execution disabled)",
                    decide_ms=decision.decide_ms,
                    server_eval_ms=decision.server_eval_ms,
                    raw_decision=decision.raw,
                ),
                top_tool,
            )

        if handle.cancelled:
            return self._with_route(
                CommandOutcome(
                    "Cancelled",
                    text,
                    intent,
                    decision.model_score,
                    decision.confidence,
                    "Cancelled before dispatch",
                    decide_ms=decision.decide_ms,
                    server_eval_ms=decision.server_eval_ms,
                    raw_decision=decision.raw,
                ),
                top_tool,
            )

        t0 = time.perf_counter()
        tool = dispatch(intent, volume_step=self.config.volume_step)
        tool_ms = (time.perf_counter() - t0) * 1000
        state = "Completed" if tool.ok else "Error"
        return self._with_route(
            CommandOutcome(
                state,
                text,
                intent,
                decision.model_score,
                decision.confidence,
                f"{tool.status}: {tool.message}",
                decide_ms=decision.decide_ms,
                tool_ms=tool_ms,
                server_eval_ms=decision.server_eval_ms,
                raw_decision=decision.raw,
                executed=True,
            ),
            top_tool,
        )


def run_text_cli(service: CommandService, text: str, execute: bool) -> int:
    handle = service.begin_request(execute_allowed=execute)
    if handle is None:
        print("Busy", file=sys.stderr)
        return 2
    try:
        outcome = service.process_text(text, handle, execute_now=lambda: execute)
    finally:
        service.clear_active(handle)
    _print_outcome(outcome)
    return 0 if outcome.state in {"Preview", "Completed", "Rejected"} else 1


def _print_outcome(outcome: CommandOutcome) -> None:
    print(
        json.dumps(
            {
                "state": outcome.state,
                "transcript": outcome.transcript,
                "intent": outcome.intent,
                "model_score": outcome.model_score,
                "confidence": outcome.confidence,
                "result": outcome.result_text,
                "decide_ms": round(outcome.decide_ms, 1),
                "stt_ms": round(outcome.stt_ms, 1),
                "tool_ms": round(outcome.tool_ms, 1),
                "server_eval_ms": None if outcome.server_eval_ms is None else round(outcome.server_eval_ms, 1),
                "executed": outcome.executed,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def run_evaluate(service: CommandService, path: Path) -> int:
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))

    supported_total = 0
    supported_correct_accepted = 0
    rejection_total = 0
    rejection_false_accept = 0
    failures: list[dict[str, Any]] = []

    for row in rows:
        text = row["text"]
        expect = row["expect"]  # intent id or "reject"
        handle = service.begin_request(execute_allowed=False)
        assert handle is not None
        try:
            outcome = service.process_text(text, handle, execute_now=lambda: False)
        finally:
            service.clear_active(handle)

        if expect == "reject":
            rejection_total += 1
            ok = outcome.state == "Rejected"
            if not ok:
                rejection_false_accept += 1
                failures.append({"text": text, "expect": expect, "got": outcome.intent, "state": outcome.state})
        else:
            supported_total += 1
            ok = outcome.state in {"Preview", "Completed"} and outcome.intent == expect
            # For evaluation, accepted-correct means classified as that intent with acceptance.
            if outcome.state == "Rejected":
                ok = False
            if ok:
                supported_correct_accepted += 1
            else:
                failures.append(
                    {
                        "text": text,
                        "expect": expect,
                        "got": outcome.intent,
                        "state": outcome.state,
                        "score": outcome.model_score,
                        "reason": outcome.result_text,
                    }
                )

    report = {
        "supported_total": supported_total,
        "supported_correct_accepted": supported_correct_accepted,
        "supported_rate": None if not supported_total else supported_correct_accepted / supported_total,
        "rejection_total": rejection_total,
        "rejection_false_accepts": rejection_false_accept,
        "failures": failures,
        "threshold": service.client.acceptance_threshold,
        "model": service.client.model,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    # Goals, not manufactured: always exit 0 after reporting unless service broken.
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="project-VEGA PoC")
    parser.add_argument(
        "--version",
        action="version",
        version=format_version(),
    )
    parser.add_argument("--text", help="Run one typed command through the real path")
    parser.add_argument("--dry-run", action="store_true", help="Preview only (no tool dispatch)")
    parser.add_argument("--execute", action="store_true", help="Allow tool dispatch for --text")
    parser.add_argument("--evaluate", type=Path, help="Evaluate intents JSONL (never executes)")
    parser.add_argument("--config", type=Path, default=None)
    args = parser.parse_args(argv)

    config = load_config(args.config)
    try:
        import atexit
        from context.model_startup import start_model_warmup, shutdown_model_workers
        start_model_warmup(getattr(config, "raw", None))
        atexit.register(shutdown_model_workers)
    except Exception:
        pass
    service = CommandService(config)

    if args.evaluate:
        return run_evaluate(service, args.evaluate)

    if args.text is not None:
        execute = bool(args.execute) and not args.dry_run
        return run_text_cli(service, args.text, execute=execute)

    from ui import run_app

    return run_app(service)


if __name__ == "__main__":
    raise SystemExit(main())
