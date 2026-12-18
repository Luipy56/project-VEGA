"""Experimental VEGA Core inference backend (no Pydantic AI).

Selected via::

    export VEGA_AGENT_BACKEND=vega_core

Fail closed if the experimental Core package cannot be imported.
Never silently falls back to pydantic_ai / legacy harness.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Mapping

from context.orchestrate import OrchestrationResult
from listen.logging_util import log_conversation_event, log_event
from context import core_run_diag
from context.generative_model import FALLBACK_MODEL, resolve_generative_model

EventCallback = Callable[[str, dict[str, Any]], None]

_ROOT = Path(__file__).resolve().parents[1]
_CORE_DIR = _ROOT / "experiments" / "phase2b" / "vega_core"
_lock = threading.RLock()
_core_instance: Any | None = None
_last_diag: dict[str, Any] | None = None
_IMPORT_ERROR: str | None = None


def _ensure_core_path() -> None:
    core = str(_CORE_DIR)
    if core not in sys.path:
        sys.path.insert(0, core)


def core_import_ok() -> tuple[bool, str]:
    """Return (ok, detail). Used by launcher gates."""
    global _IMPORT_ERROR
    try:
        _ensure_core_path()
        import core as _core  # type: ignore  # noqa: F401
        import ollama_client as _oc  # type: ignore  # noqa: F401
        import validate as _v  # type: ignore  # noqa: F401

        del _core, _oc, _v
        _IMPORT_ERROR = None
        return True, str(_CORE_DIR)
    except Exception as exc:  # noqa: BLE001
        _IMPORT_ERROR = f"{type(exc).__name__}: {exc}"
        return False, _IMPORT_ERROR


def _digest(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:12]


def _execute_allowed(prompt_config: Mapping[str, Any] | None) -> bool:
    data = dict(prompt_config or {})
    if "_execute_allowed" in data:
        return bool(data.get("_execute_allowed"))
    env = (os.environ.get("VEGA_EXECUTE_ALLOWED") or "").strip().casefold()
    if env in {"1", "true", "yes", "on"}:
        return True
    if env in {"0", "false", "no", "off"}:
        return False
    return False


def _diag_enabled() -> bool:
    return core_run_diag.core_diag_enabled()


def _diag_dir() -> Path:
    return core_run_diag.diag_dir()


def last_core_diagnostics() -> dict[str, Any] | None:
    with _lock:
        return dict(_last_diag) if _last_diag else None


def clear_vega_core_conversation() -> None:
    global _core_instance
    with _lock:
        _core_instance = None


def reset_vega_core_session(*, reason: str = "reset") -> None:
    clear_vega_core_conversation()
    log_event("vega_core", "vega_core.session_reset", level="INFO", reason=reason)


def startup_verification(*, prompt_config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Collect visible startup identity for logs / preflight."""
    ok, detail = core_import_ok()
    if not ok:
        raise RuntimeError(f"experimental_core_unavailable: {detail}")

    _ensure_core_path()
    from assemble import Budget, load_schema, load_system_prompt  # type: ignore

    system = load_system_prompt(_CORE_DIR)
    schema = load_schema(_CORE_DIR, response_only=False)
    budget = Budget()
    model = resolve_generative_model(
        prompt_config if isinstance(prompt_config, Mapping) else None
    )
    commit = ""
    try:
        import subprocess

        commit = (
            subprocess.check_output(
                ["git", "-C", str(_ROOT), "rev-parse", "--short", "HEAD"],
                text=True,
            ).strip()
        )
    except Exception:
        commit = "unknown"

    tts_engine = "qwen3_ref_b"
    ref = str(
        Path.home()
        / "Library/Caches/vega-voice-lab/refs/excerpt_01b_v1.wav"
    )
    payload = {
        "git_commit": commit,
        "launcher_name": os.environ.get("VEGA_LAUNCHER_NAME")
        or "VEGA Core Experimental",
        "effective_harness": "vega_core",
        "model": model,
        "provider_endpoint": "http://127.0.0.1:11434/api/chat",
        "system_prompt_digest": _digest(system),
        "system_prompt_chars": len(system),
        "json_schema_enabled": True,
        "schema_id": schema.get("$id"),
        "context_window": budget.num_ctx,
        "generation_reserve": budget.reserve_generation_tokens,
        "tts_engine": tts_engine,
        "tts_reference": ref,
        "execute_allowed_default": False,
        "core_path": str(_CORE_DIR),
        "pydantic_ai_in_path": False,
        "legacy_preflight": False,
        "legacy_language_retry": False,
        "legacy_compaction": False,
    }
    log_event("vega_core", "vega_core.startup_verification", level="INFO", **payload)
    if _diag_enabled():
        try:
            core_run_diag.ensure_snapshots(
                system_prompt=system,
                schema=schema,
                schema_only=load_schema(_CORE_DIR, response_only=True),
                inference_options={
                    "think": False,
                    "temperature": 0.0,
                    "num_ctx": budget.num_ctx,
                    "num_predict": budget.reserve_generation_tokens,
                    "model": model,
                },
            )
        except Exception:
            pass
    # Visible banner for terminal / preflight capture
    print("=== VEGA Core Experimental — startup verification ===", flush=True)
    for k, v in payload.items():
        print(f"{k}={v}", flush=True)
    print("=== end startup verification ===", flush=True)
    return payload


def _get_core(*, execute_allowed: bool, cancel_event: Any | None) -> Any:
    global _core_instance
    _ensure_core_path()
    from core import VegaCore  # type: ignore
    from memory import monotonic_clock  # type: ignore
    from operations import mock_system_status  # type: ignore

    def collector() -> dict[str, Any]:
        try:
            from context.mac_awareness import mac_system_snapshot

            return mac_system_snapshot(process_limit=5)
        except Exception as exc:  # noqa: BLE001
            data = mock_system_status()
            data["ok"] = False
            data["error"] = f"collector:{exc}"
            return data

    with _lock:
        if _core_instance is None:
            core = VegaCore(
                execute_allowed=bool(execute_allowed),
                system_status_collector=collector,
            )
            # Prefer real monotonic timing for ambient expiry in live runs.
            core.memory.ambient.clock_fn = monotonic_clock
            _core_instance = core
        else:
            _core_instance.execute_allowed = bool(execute_allowed)
        if cancel_event is not None:
            try:
                _core_instance.cancel_requested = bool(
                    cancel_event() if callable(cancel_event) else cancel_event
                )
            except Exception:
                _core_instance.cancel_requested = False
        else:
            _core_instance.cancel_requested = False
        return _core_instance


def _make_provider(schema_full: dict[str, Any], schema_only: dict[str, Any], budget: Any):
    _ensure_core_path()
    from ollama_client import chat  # type: ignore

    def provider(messages: list[dict[str, str]], meta: dict[str, Any]) -> dict[str, Any]:
        response_only = bool(meta.get("response_only"))
        schema = schema_only if response_only else schema_full
        result = chat(
            messages,
            schema=schema,
            model=str(meta.get("model") or FALLBACK_MODEL),
            num_ctx=int(meta.get("num_ctx") or budget.num_ctx),
            num_predict=int(meta.get("num_predict") or budget.reserve_generation_tokens),
        )
        return result

    return provider


def _english_gate(
    speech: str | None,
    display: str | None,
    prompt_config: Mapping[str, Any] | None = None,
) -> tuple[str | None, str | None, bool]:
    """Keep English user-facing text. No model retry on this Core path."""
    from context.output_policy import (
        ENGLISH_POLICY_ERROR,
        assistant_output_language,
        looks_non_english_prose,
    )

    lang = assistant_output_language(
        dict(prompt_config) if isinstance(prompt_config, Mapping) else None
    )
    if lang != "en":
        return speech, display, False
    spoken = (speech or "").strip()
    visible = (display or "").strip()
    if spoken and looks_non_english_prose(spoken):
        if visible and not looks_non_english_prose(visible):
            return visible, visible, False
        return ENGLISH_POLICY_ERROR, ENGLISH_POLICY_ERROR, True
    if (not spoken) and visible and looks_non_english_prose(visible):
        return None, ENGLISH_POLICY_ERROR, True
    return speech, display, False


def _tts_speak_text(speech: str | None, display: str | None) -> tuple[str, str]:
    """Choose speakable English text when policy is EN.

    JSON contract: missing ``speech`` means no TTS. Display-only stays silent.
    Never promote ``display`` to speech when ``speech`` is absent.

    When ``speech`` is present but non-English and ``display`` is English,
    English enforcement may speak the display text. No extra semantic routing.
    """
    spoken = (speech or "").strip()
    visible = (display or "").strip()
    if not spoken:
        return "", "display_only" if visible else "silent"
    try:
        from context.output_policy import looks_non_english_prose

        if looks_non_english_prose(spoken):
            if visible and not looks_non_english_prose(visible):
                return visible, "prefer_english_display"
            return spoken, "non_english_speech"
    except Exception:
        pass
    return spoken, "speech"


def _complete_silent_speech_turn() -> None:
    """Release MQ speech wait when this turn enqueued no audio."""
    try:
        from context.tts_local import get_speech_queue

        get_speech_queue().mark_speech_turn_complete(reason="vega_core_silent")
    except Exception:
        pass


def _speak_segments(
    *,
    text: str | None,
    display: str | None,
    user_text: str,
    cancel_event: Any | None,
    kind_prefix: str,
    prompt_config: Mapping[str, Any] | None = None,
    finalize: bool = True,
) -> dict[str, Any]:
    """Enqueue sentence-aware segments via existing SpeechQueue / MQ drain path."""
    from context.speech_scheduler import SpeechScheduler, TTSConfig
    from context.speech_segment import segment_speech
    from context.tts_local import get_speech_queue, tts_enabled

    spoken, speak_reason = _tts_speak_text(text, display)
    visible = (display or text or "").strip()
    metrics: dict[str, Any] = {
        "segments": 0,
        "spoken_chars": len(spoken),
        "tts_enabled": False,
        "backend_per_fragment": [],
        "speak_reason": speak_reason,
        "effective_backend": None,
    }
    if not spoken and not visible:
        if finalize:
            _complete_silent_speech_turn()
        return metrics

    pc = dict(prompt_config) if isinstance(prompt_config, Mapping) else None
    if not tts_enabled(pc) or not spoken:
        metrics["display_only"] = visible
        if finalize:
            _complete_silent_speech_turn()
        return metrics

    epoch = int(time.time() * 1000) & 0x7FFFFFFF
    turn_id = uuid.uuid4().hex[:12]
    cfg = TTSConfig.from_prompt_config(pc)
    sched = SpeechScheduler(
        user_text=user_text,
        conversation_id="vega_core",
        turn_id=turn_id,
        epoch=epoch,
        cfg=cfg,
    )
    try:
        sched.safe.display_text = visible
        sched.safe.final_answer_text = spoken
    except Exception:
        pass

    parts = segment_speech(spoken)
    metrics["segments"] = len(parts)
    metrics["tts_enabled"] = True
    metrics["fragment_previews"] = [p[:80] for p in parts]
    q = get_speech_queue()
    for i, part in enumerate(parts):
        if cancel_event is not None:
            try:
                if cancel_event() if callable(cancel_event) else bool(cancel_event):
                    sched.cancel()
                    metrics["canceled"] = True
                    break
            except Exception:
                pass
        kind = "final" if (finalize and i == len(parts) - 1) else "fragment"
        # Prefetch is owned by SpeechQueue prepare+play while the prior fragment plays.
        sched._enqueue(part, kind, force=True)  # noqa: SLF001 — intentional Core path
        metrics["backend_per_fragment"].append(
            {
                "i": i,
                "chars": len(part),
                "backend": "queued",
                "error": None,
                "kind": kind_prefix + kind,
            }
        )
        log_event(
            "vega_core",
            "vega_core.tts_fragment",
            level="INFO",
            index=i,
            chars=len(part),
            backend="queued",
            preview=part[:120],
            speak_reason=speak_reason,
        )

    if finalize:
        try:
            sched.queue.mark_speech_turn_complete(reason="vega_core_segments_done")
        except Exception:
            pass
        # Wait for synthesis/playback so effective backend is populated.
        try:
            drain = sched.queue.wait_turn_drain(epoch=epoch, timeout=120.0)
            metrics["drain"] = drain
        except Exception as exc:  # noqa: BLE001
            metrics["drain_error"] = str(exc)

    frags: list[dict[str, Any]] = []
    try:
        if hasattr(q, "take_fragment_diags"):
            frags = q.take_fragment_diags(epoch=epoch)
    except Exception:
        frags = []
    if frags:
        metrics["backend_per_fragment"] = frags
        metrics["fragment_count"] = len(frags)
        for i, frag in enumerate(frags):
            frag["index"] = i
            frag["count"] = len(frags)
    be = getattr(q.backend, "last_path", None) if q.backend else None
    err = getattr(q.backend, "last_error", None) if q.backend else None
    if (not be or be == "none") and frags:
        be = frags[-1].get("backend") or be
        err = frags[-1].get("error") if err is None else err
    if (not be or be == "none") and q.backend is not None:
        name = getattr(q.backend, "name", None)
        if name:
            be = name
    metrics["effective_backend"] = be
    metrics["effective_error"] = err
    ref = None
    if frags:
        ref = frags[-1].get("reference")
    if not ref and q.backend is not None:
        cfg = getattr(q.backend, "cfg", None)
        if isinstance(cfg, dict):
            ref = cfg.get("ref_audio")
    metrics["tts_reference"] = ref
    log_event(
        "vega_core",
        "vega_core.tts_backend_effective",
        level="INFO",
        backend=be,
        error=err,
        gen_s=getattr(q.backend, "last_gen_s", None) if q.backend else None,
        ttfa_s=getattr(q.backend, "last_ttfa_s", None) if q.backend else None,
        segments=metrics["segments"],
        speak_reason=speak_reason,
    )
    if (os.environ.get("VEGA_TTS_REF_B_STRICT") or "1").strip() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        path = str(be or "")
        if path.endswith("say_fallback") or path == "say_fallback":
            metrics["voice_identity_breach"] = path
            log_event(
                "vega_core",
                "vega_core.tts_voice_identity_breach",
                level="ERROR",
                backend=path,
            )
        if path in {"ref_b_failed_no_fallback", "qwen3_unavailable"} or (
            err and "ref_b" in str(err)
        ):
            metrics["tts_failed"] = True
            log_event(
                "vega_core",
                "vega_core.tts_ref_b_failed",
                level="ERROR",
                backend=path,
                error=err,
            )
    metrics["scheduler"] = sched.metrics()
    return metrics


def _sync_history_to_delivery(
    core: Any,
    *,
    delivered_speech: str | None,
    delivered_display: str | None,
    user_facing: str,
    silent: bool,
    failed: bool,
) -> None:
    """Store the assistant text the user actually received.

    Operational markers stay out of dialogue. Silent turns keep the silent
    boundary already written by Core. Host operational errors stay out of
    assistant history; the GUI notification is not model dialogue.
    """
    try:
        msgs = core.memory.conversation.messages
    except Exception:
        return
    while msgs and msgs[-1].get("role") == "assistant":
        content = str(msgs[-1].get("content") or "")
        if content.startswith("[operation_failure]") or content.startswith("[operation_turn"):
            msgs.pop()
            continue
        break
    if failed:
        # Keep the user request. Do not store host errors as assistant speech.
        while msgs and msgs[-1].get("role") == "assistant":
            content = str(msgs[-1].get("content") or "")
            if (
                content.startswith("[")
                or content.startswith("Operation not executed")
                or content.startswith("Request failed")
            ):
                msgs.pop()
                continue
            break
        return
    if silent:
        return
    spoken = (delivered_speech or "").strip()
    visible = (delivered_display or "").strip()
    if spoken:
        text = spoken
    else:
        text = visible
    if not text:
        return
    stamp = None
    if msgs and msgs[-1].get("role") == "assistant":
        stamp = msgs[-1].get("ts")
    row = {"role": "assistant", "content": text}
    if stamp is not None:
        row["ts"] = stamp
    if msgs and msgs[-1].get("role") == "assistant" and not str(msgs[-1].get("content") or "").startswith("["):
        msgs[-1] = row
    else:
        msgs.append(row)



def ambient_source_allowed(frag: Any, *, current_utterance_id: str = "") -> bool:
    """Ambient pack keeps non-direct speech. Provenance uses source metadata."""
    text = (getattr(frag, "text", None) or "").strip()
    if not text:
        return False
    source = str(getattr(frag, "source", "") or "ambient").strip() or "ambient"
    if source in {"direct", "typed", "wake", "command"}:
        return False
    uid = str(getattr(frag, "utterance_id", "") or "").strip()
    current = (current_utterance_id or "").strip()
    if current and uid and uid == current:
        return False
    return True


def orchestrate_vega_core_query(
    buffer: Any,
    query: str,
    *,
    prompt_config: Mapping[str, Any] | None = None,
    on_phase: Callable[[str, int], None] | None = None,
    on_event: EventCallback | None = None,
    mock_handlers: dict[str, Callable[..., str]] | None = None,
    cancel_event: Any | None = None,
    stream: bool = False,
) -> OrchestrationResult:
    """One user turn through Minimal VEGA Core + native Ollama JSON schema."""
    del mock_handlers, stream, on_event  # Maestro / PAI tools not used
    started = time.perf_counter()
    phases: list[str] = []
    cleaned = (query or "").strip()

    def _phase(name: str) -> None:
        phases.append(name)
        if on_phase is not None:
            try:
                on_phase(name, len(phases))
            except Exception:
                pass

    ok, detail = core_import_ok()
    if not ok:
        return OrchestrationResult(
            ok=False,
            text="",
            reason=f"experimental_core_unavailable: {detail}",
            status="core_missing",
            iterations=0,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
            phases=tuple(phases),
            prompt_version="vega_core",
        )

    if not cleaned:
        return OrchestrationResult(
            ok=False,
            text="",
            reason="empty query",
            status="",
            iterations=0,
            elapsed_ms=0.0,
            phases=tuple(phases),
            prompt_version="vega_core",
        )

    execute_allowed = _execute_allowed(prompt_config)
    _phase("thinking")

    # Pack ambient from product TemporalBuffer (request-only; never a second store).
    core = _get_core(execute_allowed=execute_allowed, cancel_event=cancel_event)
    try:
        core.memory.ambient.clear()
        if buffer is not None and getattr(getattr(buffer, "config", None), "enabled", False):
            from context.retrieve import retrieve_last_segments

            # Real API: TemporalBuffer.list() — buffer itself is not iterable.
            frags = buffer.list() if hasattr(buffer, "list") else []
            selected = retrieve_last_segments(frags, k=6) or []
            packed = 0
            excluded = 0
            current_uid = ""
            if isinstance(prompt_config, Mapping):
                current_uid = str(prompt_config.get("_utterance_id") or "").strip()
            for frag in selected:
                if not ambient_source_allowed(frag, current_utterance_id=current_uid):
                    excluded += 1
                    continue
                text = (getattr(frag, "text", None) or "").strip()
                stamp = getattr(frag, "ts", None)
                core.memory.ambient.append(text, ts=stamp)
                packed += 1
            excluded += max(0, len(frags) - len(selected))
            core._diag_ambient = {
                "buffer_frags": len(frags),
                "selected": packed,
                "excluded": excluded,
                "retrieve_k": len(selected),
            }
            log_event(
                "vega_core",
                "vega_core.ambient_packed",
                level="INFO",
                buffer_frags=len(frags),
                packed=packed,
                excluded=excluded,
            )
    except Exception as exc:  # noqa: BLE001
        log_event(
            "vega_core",
            "vega_core.ambient_pack_failed",
            level="WARNING",
            error=str(exc),
        )

    _ensure_core_path()
    from assemble import Budget, load_schema  # type: ignore

    budget = Budget()
    schema_full = load_schema(_CORE_DIR, response_only=False)
    schema_only = load_schema(_CORE_DIR, response_only=True)
    gen_model = resolve_generative_model(prompt_config)
    _inner_provider = _make_provider(schema_full, schema_only, budget)

    def provider(messages, meta, _inner=_inner_provider, _m=gen_model):
        meta = dict(meta or {})
        meta.setdefault("model", _m)
        return _inner(messages, meta)


    events: list[tuple[str, dict[str, Any]]] = []

    def _on_core_event(kind: str, payload: dict[str, Any]) -> None:
        events.append((kind, payload))
        if kind == "ack":
            ack_speech = payload.get("speech")
            ack_display = payload.get("display")
            ack_speech, ack_display, _blocked = _english_gate(
                ack_speech if isinstance(ack_speech, str) else None,
                ack_display if isinstance(ack_display, str) else None,
                prompt_config,
            )
            if (ack_speech or "").strip() or (ack_display or "").strip():
                _phase("tool")
                _speak_segments(
                    text=ack_speech if isinstance(ack_speech, str) else None,
                    display=ack_display if isinstance(ack_display, str) else None,
                    user_text=cleaned,
                    cancel_event=cancel_event,
                    kind_prefix="ack_",
                    prompt_config=prompt_config,
                    finalize=False,
                )

    core.on_event = _on_core_event
    _phase("infer")
    try:
        result = core.turn(
            cleaned,
            provider=provider,
            provider_data_class="measured_provider",
            pack_ambient=True,
        )
    except Exception as exc:  # noqa: BLE001
        return OrchestrationResult(
            ok=False,
            text="",
            reason=f"vega_core_turn:{exc}",
            status="error",
            iterations=len(phases),
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
            phases=tuple(phases),
            prompt_version="vega_core",
        )

    speech = result.speech
    display = result.display if result.display is not None else result.speech
    speech, display, english_blocked = _english_gate(speech, display, prompt_config)
    tts_meta: dict[str, Any] = {}
    if result.ok and (speech or display):
        _phase("speak")
        # Avoid double-speaking ack if final equals ack-only path already spoken
        already_ack = any(k == "ack" for k, _ in events)
        if speech and already_ack and any(
            k == "final" for k, _ in events
        ):
            # final event already emitted inside Core; still segment-speak final
            pass
        tts_meta = _speak_segments(
            text=speech,
            display=display,
            user_text=cleaned,
            cancel_event=cancel_event,
            kind_prefix="final_",
            prompt_config=prompt_config,
            finalize=True,
        )
    elif result.ok and result.silent:
        _phase("silent")
        _complete_silent_speech_turn()

    user_facing = (display or speech or "").strip()
    if not result.ok:
        # Denied / failed: never claim success; surface structured reason.
        # Model speech/display is discarded with the denied action. The host
        # cannot tell an independent explanation from an unverified success
        # claim without a semantic heuristic, so fail-closed stays in force.
        err = result.validation_error or "operation_not_successful"
        if result.action_results:
            user_facing = (
                f"Operation not executed ({result.action_results[0].get('error') or err})."
            )
        else:
            user_facing = f"Request failed ({err})."

    if tts_meta.get("voice_identity_breach") or tts_meta.get("tts_failed"):
        user_facing = (
            (display or speech or user_facing)
            + "\n[TTS Reference B failed; response shown as text only.]"
        ).strip()

    turn_index = core_run_diag.next_turn_index() if _diag_enabled() else None
    turn_id = uuid.uuid4().hex[:10]
    request_id = None
    try:
        if isinstance(prompt_config, Mapping):
            request_id = prompt_config.get("_request_id")
    except Exception:
        request_id = None
    ambient_counts = getattr(core, "_diag_ambient", None) or {}
    tts_submitted = _tts_speak_text(speech, display)[0]
    transformations = [
        {"stage": "model_speech", "text": result.speech},
        {"stage": "model_display", "text": result.display},
        {"stage": "english_gate_speech", "text": speech},
        {"stage": "english_gate_display", "text": display},
        {
            "stage": "tts_submitted",
            "text": tts_submitted,
            "reason": tts_meta.get("speak_reason"),
        },
        {"stage": "gui_displayed", "text": user_facing},
    ]
    assembly = result.assembly_meta or {}
    usage = result.measured_usage if isinstance(result.measured_usage, dict) else {}
    perf = core_run_diag.performance_from_usage(
        usage,
        num_ctx=assembly.get("num_ctx"),
        estimated_tokens=assembly.get("est_tokens_with_schema"),
    )
    if result.compaction:
        perf["compaction"] = result.compaction
    frags = tts_meta.get("backend_per_fragment") if isinstance(tts_meta, dict) else None
    if isinstance(frags, list) and frags:
        synth = [f.get("synth_s") for f in frags if isinstance(f, dict)]
        play = [f.get("play_s") for f in frags if isinstance(f, dict)]
        if synth and all(isinstance(x, (int, float)) for x in synth):
            perf["tts_synth_s"] = round(sum(float(x) for x in synth), 3)
        if play and all(isinstance(x, (int, float)) for x in play):
            perf["tts_play_s"] = round(sum(float(x) for x in play), 3)
    try:
        from context.tts_local import get_speech_queue

        ttfa = getattr(get_speech_queue().backend, "last_ttfa_s", None)
        if ttfa is not None:
            perf["tts_ttfa_s"] = ttfa
    except Exception:
        pass
    perf["end_to_end_ms"] = round((time.perf_counter() - started) * 1000.0, 3)
    system_prompt = getattr(core, "system_prompt", "")
    schema_obj = getattr(core, "schema", None)
    diag = {
        "run_id": core_run_diag.run_id(),
        "turn_id": turn_id,
        "turn_index": turn_index,
        "request_id": request_id,
        "git_commit": core_run_diag.git_commit(),
        "effective_backend": "vega_core",
        "original_input": query,
        "cleaned_request": cleaned,
        "ambient_selected": ambient_counts.get("selected"),
        "ambient_excluded": ambient_counts.get("excluded"),
        "ambient_buffer_frags": ambient_counts.get("buffer_frags"),
        "system_prompt_snapshot": "core_diag/system_prompt.txt",
        "system_prompt_chars": len(system_prompt or ""),
        "history": list(result.outgoing_messages or []),
        "outgoing_messages": result.outgoing_messages,
        "schema": schema_obj,
        "inference_options": result.inference_options,
        "raw_model_content": result.raw_model_content,
        "parsed_json": result.parsed_json,
        "validated_json": result.validated_json,
        "inference_rounds": result.inference_rounds,
        "ok": result.ok,
        "model_valid": result.model_valid,
        "operation_success": result.operation_success,
        "validation_error": result.validation_error,
        "silent": bool(result.silent),
        "execute_allowed": execute_allowed,
        "authorization": {
            "execute_allowed": execute_allowed,
            "decision": (
                "allowed"
                if execute_allowed
                else ("denied" if result.actions else "not_requested")
            ),
        },
        "actions": result.actions,
        "action_results": result.action_results,
        "measured_usage": result.measured_usage,
        "assembly_meta": result.assembly_meta,
        "compaction": result.compaction,
        "events": [{"kind": k, "payload": p} for k, p in events],
        "tts": tts_meta,
        "speech": speech,
        "display": display,
        "gui_text": user_facing,
        "tts_text": tts_submitted,
        "transformations": transformations,
        "data_class": result.data_class,
        "user_facing": user_facing,
        "performance": perf,
        "rejection_reason": (
            None if result.ok else (result.validation_error or "vega_core_failed")
        ),
    }
    global _last_diag
    with _lock:
        _last_diag = diag
    try:
        _sync_history_to_delivery(
            core,
            delivered_speech=speech,
            delivered_display=display,
            user_facing=user_facing,
            silent=bool(result.silent),
            failed=not bool(result.ok),
        )
    except Exception:
        pass
    if _diag_enabled():
        try:
            core_run_diag.ensure_snapshots(
                system_prompt=system_prompt or "",
                schema=schema_obj or {},
                schema_only=getattr(core, "schema_only", {}) or {},
                inference_options=result.inference_options,
            )
        except Exception:
            pass
        path = core_run_diag.write_turn(diag)
        log_event(
            "vega_core",
            "vega_core.diag_written",
            level="INFO",
            path=str(path) if path else "",
            turn_id=turn_id,
        )
    try:
        log_conversation_event(
            "request",
            cleaned,
            source="core",
            turn_id=turn_id,
            request_id=request_id,
        )
        if result.validation_error == "canceled":
            log_conversation_event("canceled", cleaned, turn_id=turn_id)
        elif not result.ok:
            log_conversation_event(
                "rejected" if result.actions else "failed",
                user_facing,
                turn_id=turn_id,
                reason=result.validation_error,
            )
        elif result.silent:
            log_conversation_event("silent", "", turn_id=turn_id)
        else:
            if speech:
                log_conversation_event("speech", speech, turn_id=turn_id)
            if display and display != speech:
                log_conversation_event(
                    "display",
                    display,
                    turn_id=turn_id,
                    different_from_speech=True,
                )
            elif display and not speech:
                log_conversation_event(
                    "display",
                    display,
                    turn_id=turn_id,
                    display_only=True,
                )
    except Exception:
        pass

    elapsed = (time.perf_counter() - started) * 1000.0
    return OrchestrationResult(
        ok=bool(result.ok),
        text=user_facing,
        reason="" if result.ok else (result.validation_error or "vega_core_failed"),
        status="completed" if result.ok else "error",
        iterations=len(phases),
        elapsed_ms=elapsed,
        phases=tuple(phases),
        prompt_version="vega_core",
        raw={
            "execute_allowed": execute_allowed,
            "operation_success": result.operation_success,
            "model_valid": result.model_valid,
            "action_results": result.action_results,
            "measured_usage": result.measured_usage,
            "tts_segments": tts_meta.get("segments"),
        },
    )
