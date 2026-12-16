"""Agent Local-backed orchestration for VEGA (replaces custom Qwen loop when enabled).

Keeps Apple Speech / Laya / VEMA transport / GUI unchanged. Uses Agent Local for
sessionful Qwen decisions; executes VEMA tools in Python at the host boundary.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from context.agent_local_client import (
    AgentLocalClient,
    AgentLocalConfig,
    AgentLocalError,
    agent_backend_name,
    agent_local_config_from_app,
)
from context.agent_local_tools import (
    execute_agent_local_action,
    parse_agent_local_action,
)
from context.buffer import TemporalBuffer
from context.orchestrate import (
    OrchestrationResult,
    clear_orchestration_conversation,
    record_vega_turn,
)
from context.vema_clarify import get_pending_clarification
from context.vema_session_cache import get_maestro_session_cache
from listen.logging_util import log_event

logger = logging.getLogger(__name__)

PROMPTS_DIR = Path(__file__).resolve().with_name("prompts")
PROMPT_PATH = PROMPTS_DIR / "agent_local.md"


def agent_local_prompt_path(prompt_config: Mapping[str, Any] | None = None) -> Path:
    """Resolve A0/A1/default Agent Local contract path."""
    variant = "a0"
    if isinstance(prompt_config, Mapping):
        section = prompt_config.get("agent_local")
        if isinstance(section, Mapping):
            variant = str(section.get("prompt_variant") or "a0").strip().casefold()
        agent = prompt_config.get("agent")
        if isinstance(agent, Mapping) and agent.get("prompt_variant"):
            variant = str(agent.get("prompt_variant")).strip().casefold()
    if variant in {"a1", "improved", "v2"}:
        return PROMPTS_DIR / "agent_local_a1.md"
    if variant in {"a0", "baseline", "original"}:
        path = PROMPTS_DIR / "agent_local_a0.md"
        return path if path.is_file() else PROMPT_PATH
    return PROMPT_PATH

_session_lock = threading.RLock()
_active_chat_id: str | None = None
_client: AgentLocalClient | None = None


@dataclass
class _SessionState:
    chat_id: str
    created_ms: float


def _load_system_contract(prompt_config: Mapping[str, Any] | None = None) -> str:
    try:
        return agent_local_prompt_path(prompt_config).read_text(encoding="utf-8").strip()
    except OSError:
        return (
            "You are VEGA. Reply with a single JSON object. "
            'Use action=answer or maestro_work / maestro_request_status / '
            "maestro_session_meta / maestro_list_sessions. "
            "Project investigation must use maestro_work, never list_sessions alone."
        )


def get_or_create_agent_local_client(
    prompt_config: Mapping[str, Any] | None,
    *,
    project_root: Path | None = None,
) -> AgentLocalClient:
    global _client
    with _session_lock:
        if _client is not None:
            return _client
        root = project_root
        if root is None and isinstance(prompt_config, Mapping):
            raw_root = prompt_config.get("_project_root")
            if raw_root:
                root = Path(str(raw_root))
        cfg = agent_local_config_from_app(prompt_config, project_root=root)
        _client = AgentLocalClient(cfg)
        return _client


def reset_agent_local_client() -> None:
    """Drop cached client (tests / config reload)."""
    global _client, _active_chat_id
    with _session_lock:
        if _client is not None and not _client.config.session_persistence:
            try:
                _client.clear_ephemeral_sessions()
            except Exception:  # noqa: BLE001
                pass
        _client = None
        _active_chat_id = None


def clear_agent_local_conversation() -> None:
    """Clear Agent Local session id and ephemeral stores; also clear VEGA turns."""
    global _active_chat_id
    with _session_lock:
        client = _client
        _active_chat_id = None
        if client is not None and not client.config.session_persistence:
            try:
                removed = client.clear_ephemeral_sessions()
                log_event(
                    "agent_local",
                    "agent_local.sessions.cleared",
                    removed=removed,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("agent_local clear failed: %s", exc)
    clear_orchestration_conversation()


def active_agent_session_id() -> str:
    with _session_lock:
        return _active_chat_id or ""


def _ensure_chat(client: AgentLocalClient) -> str:
    global _active_chat_id
    with _session_lock:
        if _active_chat_id:
            return _active_chat_id
        chat_id = client.create_chat()
        _active_chat_id = chat_id
        return chat_id


def _build_turn_prompt(
    *,
    user_text: str,
    pending_block: str,
    recent_maestro: str,
    prompt_config: Mapping[str, Any] | None = None,
) -> str:
    contract = _load_system_contract(prompt_config)
    parts = [
        contract,
        "",
        "### Current user request",
        user_text.strip(),
    ]
    if pending_block.strip():
        parts.extend(["", "### Pending Maestro clarification", pending_block.strip()])
    if recent_maestro.strip():
        parts.extend(["", "### Recent Maestro sessions (hints only)", recent_maestro.strip()])
    parts.extend(
        [
            "",
            "Respond with ONE JSON object only (no markdown fence if possible).",
        ]
    )
    return "\n".join(parts)


def _format_pending() -> str:
    pending = get_pending_clarification()
    if pending is None:
        return ""
    lines = [
        f"request_id={pending.request_id}",
        f"message={pending.message}",
    ]
    for i, c in enumerate(pending.candidates[:5], start=1):
        lines.append(f"candidate_{i}={c}")
    return "\n".join(lines)


def _format_recent() -> str:
    rows = get_maestro_session_cache().list_for_prompt()
    if not rows:
        return "(none)"
    lines = []
    for i, row in enumerate(rows[:5], start=1):
        lines.append(
            f"recent_{i}: session_ref={row.get('session_ref','')} "
            f"topic={row.get('topic','')} request_id={row.get('request_id','')}"
        )
    return "\n".join(lines)


def orchestrate_agent_local_query(
    buffer: TemporalBuffer | None,
    query: str,
    *,
    prompt_config: Mapping[str, Any] | None = None,
    on_phase: Callable[[str, int], None] | None = None,
    project_root: Path | None = None,
    cancel_event: Any | None = None,
) -> OrchestrationResult:
    """Run one Agent Local turn (+ host-side VEMA tool if selected)."""
    started = time.perf_counter()
    cleaned = (query or "").strip()
    phases: list[str] = []

    def _phase(name: str) -> None:
        phases.append(name)
        if on_phase is not None:
            try:
                on_phase(name, len(phases))
            except Exception:  # noqa: BLE001
                pass

    if not cleaned:
        return OrchestrationResult(
            ok=False,
            text="",
            reason="empty query",
            status="",
            iterations=0,
            elapsed_ms=0.0,
            phases=tuple(phases),
            prompt_version="agent_local",
        )

    # Reuse legacy pending-clarify voice selection when present.
    try:
        from context.orchestrate import _try_pending_clarify_voice

        clarified = _try_pending_clarify_voice(
            cleaned, prompt_config=prompt_config
        )
        if clarified is not None:
            _phase("clarify_voice")
            record_vega_turn(cleaned, clarified)
            return OrchestrationResult(
                ok=True,
                text=clarified,
                reason="ok",
                status="delegate_to_maestro",
                iterations=1,
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
                phases=tuple(phases),
                prompt_version="agent_local",
            )
    except Exception:  # noqa: BLE001
        pass

    try:
        client = get_or_create_agent_local_client(
            prompt_config, project_root=project_root
        )
    except AgentLocalError as exc:
        return OrchestrationResult(
            ok=False,
            text="",
            reason=str(exc),
            status="",
            iterations=0,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
            phases=tuple(phases),
        )

    _phase("agent_local_start")
    try:
        chat_id = _ensure_chat(client)
    except AgentLocalError as exc:
        return OrchestrationResult(
            ok=False,
            text="",
            reason=f"create-chat failed: {exc}",
            status="",
            iterations=0,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
            phases=tuple(phases),
        )

    turn_prompt = _build_turn_prompt(
        user_text=cleaned,
        pending_block=_format_pending(),
        recent_maestro=_format_recent(),
        prompt_config=prompt_config,
    )
    _phase("agent_local_turn")
    result = client.run_turn(
        turn_prompt, chat_id=chat_id, cancel_event=cancel_event
    )

    log_event(
        "agent_local",
        "agent_local.turn.finished",
        ok=result.ok,
        agent_session_id=chat_id,
        model=result.model,
        provider_endpoint=result.provider_endpoint,
        elapsed_ms=round(result.elapsed_ms, 1),
        resume_success=result.resume_success,
        error_type="" if result.ok else result.reason[:80],
    )

    if not result.ok:
        return OrchestrationResult(
            ok=False,
            text="",
            reason=result.reason,
            status="",
            iterations=1,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
            phases=tuple(phases),
            prompt_version="agent_local",
        )

    action = parse_agent_local_action(result.text)
    if action is None:
        # Plain text answer (model ignored JSON) — accept as answer.
        text = result.text.strip()[:8000]
        record_vega_turn(cleaned, text)
        return OrchestrationResult(
            ok=True,
            text=text,
            reason="ok",
            status="complete",
            iterations=1,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
            phases=tuple(phases),
            prompt_version="agent_local",
        )

    if action.action in {"answer", "clarify"}:
        text = (action.answer or result.text).strip()[:8000]
        record_vega_turn(cleaned, text)
        return OrchestrationResult(
            ok=bool(text),
            text=text,
            reason="ok" if text else "empty answer",
            status="complete",
            iterations=1,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
            phases=tuple(phases),
            prompt_version="agent_local",
        )

    _phase(f"tool_{action.action}")
    tool = execute_agent_local_action(
        action,
        prompt_config=prompt_config,
        original_user_text=cleaned,
    )
    log_event(
        "agent_local",
        "agent_local.tool.finished",
        selected_tool=tool.selected_tool,
        tool_result_state=tool.tool_result_state,
        client_request_id=tool.client_request_id,
        maestro_request_id=tool.maestro_request_id,
        session_ref=tool.session_ref,
        ok=tool.ok,
        agent_session_id=chat_id,
    )
    record_vega_turn(
        cleaned,
        tool.text,
        maestro_request_id=tool.maestro_request_id,
    )
    elapsed = (time.perf_counter() - started) * 1000.0
    return OrchestrationResult(
        ok=tool.ok,
        text=tool.text if tool.ok else (tool.text or tool.reason),
        reason=tool.reason,
        status="delegate_to_maestro" if tool.ok else "",
        iterations=1,
        elapsed_ms=elapsed,
        phases=tuple(phases),
        prompt_version="agent_local",
    )


def dispatch_orchestrate(
    buffer: TemporalBuffer | None,
    query: str,
    *,
    client: Any = None,
    on_phase: Callable[[str, int], None] | None = None,
    prompt_config: Mapping[str, Any] | None = None,
    project_root: Path | None = None,
    cancel_event: Any | None = None,
) -> OrchestrationResult:
    """Choose Agent Local, Pydantic AI, or legacy structured Ollama orchestration."""
    from context.local_capability import (
        is_unsupported_local_command,
        unsupported_local_user_message,
    )

    if is_unsupported_local_command(query):
        msg = unsupported_local_user_message(query)
        record_vega_turn(query, msg)
        try:
            from context.pydantic_ai_backend import last_pydantic_tool_log  # noqa: F401
            from context import pydantic_ai_backend as _pab

            with _pab._lock:
                _pab._last_tool_log = []
        except Exception:
            pass
        return OrchestrationResult(
            ok=True,
            text=msg,
            reason="unsupported_local",
            status="unsupported_local",
            iterations=0,
            elapsed_ms=0.0,
            phases=("unsupported_local",),
            prompt_version="local_capability",
        )
    backend = agent_backend_name(prompt_config)
    if backend == "agent_local":
        return orchestrate_agent_local_query(
            buffer,
            query,
            prompt_config=prompt_config,
            on_phase=on_phase,
            project_root=project_root,
            cancel_event=cancel_event,
        )
    if backend == "vega_core":
        from context.vega_core_backend import orchestrate_vega_core_query

        return orchestrate_vega_core_query(
            buffer,
            query,
            prompt_config=prompt_config,
            on_phase=on_phase,
            cancel_event=cancel_event,
        )
    if backend == "pydantic_ai":
        from context.pydantic_ai_backend import orchestrate_pydantic_ai_query

        mocks = None
        import os

        if (os.environ.get("VEGA_VEMA_MOCK") or "").strip().casefold() in {
            "1",
            "true",
            "yes",
            "on",
        }:
            from context.vema_mocks import mock_handlers

            mocks = mock_handlers()
        return orchestrate_pydantic_ai_query(
            buffer,
            query,
            prompt_config=prompt_config,
            on_phase=on_phase,
            mock_handlers=mocks,
            cancel_event=cancel_event,
        )
    from context.orchestrate import orchestrate_llm_query

    return orchestrate_llm_query(
        buffer,
        query,
        client=client,
        on_phase=on_phase,
        prompt_config=prompt_config,
    )
