"""Pydantic AI Qwen harness for VEGA (Mac-local Ollama, native VEMA tools).

Experimental backend selectable via::

    [agent]
    backend = "pydantic_ai"

Does not enable coding/filesystem tools. Conversation history is owned by
Pydantic AI (``Conversation`` / ``message_history``), including tool results.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import urlparse

from context.orchestrate import OrchestrationResult, record_vega_turn
from listen.logging_util import log_event

logger = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).resolve().with_name("prompts") / "pydantic_ai.md"
DEFAULT_MODEL = "qwen3.5:9b"
DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"


@dataclass
class PydanticAIConfig:
    model: str = DEFAULT_MODEL
    base_url: str = DEFAULT_BASE_URL
    local_only: bool = True
    timeout_seconds: float = 120.0
    max_tool_calls: int = 4
    max_requests: int = 6
    session_persistence: bool = False

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any] | None) -> PydanticAIConfig:
        data = dict(raw or {})
        base = str(data.get("base_url") or DEFAULT_BASE_URL).strip() or DEFAULT_BASE_URL
        if not base.endswith("/v1"):
            base = base.rstrip("/") + "/v1"
        try:
            timeout = float(data.get("timeout_seconds") or 120.0)
        except (TypeError, ValueError):
            timeout = 120.0
        return cls(
            model=str(data.get("model") or DEFAULT_MODEL).strip() or DEFAULT_MODEL,
            base_url=base,
            local_only=bool(data.get("local_only", True)),
            timeout_seconds=max(15.0, timeout),
            max_tool_calls=max(1, int(data.get("max_tool_calls") or 4)),
            max_requests=max(2, int(data.get("max_requests") or 6)),
            session_persistence=bool(data.get("session_persistence", False)),
        )


def _is_loopback(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").casefold()
    except Exception:
        return False
    return host in {"127.0.0.1", "localhost", "::1"}


@dataclass
class VegaDeps:
    """Deps injected into Pydantic AI tools (host VEMA + mock hooks)."""

    prompt_config: Mapping[str, Any] | None = None
    mock_handlers: dict[str, Callable[..., str]] | None = None
    tool_log: list[tuple[str, dict[str, Any], str]] = field(default_factory=list)
    original_user_text: str = ""


_lock = threading.RLock()
_conversation: Any | None = None
_conversation_id: str = ""
_agent: Any | None = None
_config: PydanticAIConfig | None = None


def reset_pydantic_ai_session() -> None:
    global _conversation, _conversation_id, _agent
    with _lock:
        _conversation = None
        _conversation_id = ""
        # Keep agent instance; drop conversation only.


def clear_pydantic_ai_conversation() -> None:
    reset_pydantic_ai_session()


def active_pydantic_conversation_id() -> str:
    with _lock:
        return _conversation_id


def _load_instructions() -> str:
    try:
        return PROMPT_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return (
            "You are VEGA. Use Maestro tools for project work. "
            "You are not a coding agent."
        )


def _build_agent(cfg: PydanticAIConfig) -> Any:
    from pydantic_ai import Agent, RunContext
    from pydantic_ai.models.ollama import OllamaModel
    from pydantic_ai.providers.ollama import OllamaProvider

    # Ensure nested tool annotations resolve for pydantic-ai Tool schema gen.
    globals()["RunContext"] = RunContext

    if cfg.local_only and not _is_loopback(cfg.base_url):
        raise RuntimeError(
            f"pydantic_ai local_only rejects non-loopback base_url: {cfg.base_url}"
        )

    model = OllamaModel(
        cfg.model,
        provider=OllamaProvider(base_url=cfg.base_url),
    )
    agent: Agent[VegaDeps, str] = Agent(
        model,
        instructions=_load_instructions(),
        deps_type=VegaDeps,
        retries=1,
        end_strategy="early",
    )

    @agent.tool
    def maestro_work(ctx: RunContext[VegaDeps], prompt: str, force_create: bool = False) -> str:
        """Delegate project investigation or authorized work to Maestro via VEMA."""
        args = {"prompt": prompt, "force_create": force_create}
        return _dispatch_tool(ctx.deps, "maestro_work", args)

    @agent.tool
    def maestro_request_status(
        ctx: RunContext[VegaDeps],
        request_id: str = "",
        client_request_id: str = "",
    ) -> str:
        """Check status of an existing Maestro request."""
        args = {
            "request_id": request_id,
            "client_request_id": client_request_id,
        }
        return _dispatch_tool(ctx.deps, "maestro_request_status", args)

    @agent.tool
    def maestro_session_meta(ctx: RunContext[VegaDeps], session_ref: str) -> str:
        """Retrieve metadata for a known Maestro session_ref."""
        args = {"session_ref": session_ref}
        return _dispatch_tool(ctx.deps, "maestro_session_meta", args)

    @agent.tool
    def maestro_list_sessions(ctx: RunContext[VegaDeps]) -> str:
        """List Maestro sessions/catalog only when the user explicitly asks."""
        return _dispatch_tool(ctx.deps, "maestro_list_sessions", {})

    return agent


def _dispatch_tool(deps: VegaDeps, name: str, args: dict[str, Any]) -> str:
    """Execute a registered VEMA tool (or mock) and log the call."""
    if deps.mock_handlers and name in deps.mock_handlers:
        out = deps.mock_handlers[name](**args)
        deps.tool_log.append((name, dict(args), str(out)))
        return str(out)

    from context.agent_local_tools import AgentLocalAction, execute_agent_local_action

    action = AgentLocalAction(
        action=name,  # type: ignore[arg-type]
        prompt=str(args.get("prompt") or ""),
        request_id=str(args.get("request_id") or ""),
        client_request_id=str(args.get("client_request_id") or ""),
        session_ref=str(args.get("session_ref") or ""),
        force_create=bool(args.get("force_create")),
    )
    # Reject empty session_ref for meta
    if name == "maestro_session_meta" and not action.session_ref.strip():
        out = "error: session_ref required"
        deps.tool_log.append((name, dict(args), out))
        return out
    # Soft-reject obviously fabricated ids for live path (tests use mocks)
    if name == "maestro_session_meta" and action.session_ref.startswith("fake_"):
        out = "error: unsupported session_ref rejected by host"
        deps.tool_log.append((name, dict(args), out))
        return out

    result = execute_agent_local_action(
        action,
        prompt_config=deps.prompt_config,
        original_user_text=deps.original_user_text,
    )
    out = result.text if result.ok else f"error: {result.reason} {result.text}"
    deps.tool_log.append((name, dict(args), out[:2000]))
    return out[:4000]


def get_or_create_pydantic_agent(
    prompt_config: Mapping[str, Any] | None,
) -> tuple[Any, PydanticAIConfig]:
    global _agent, _config
    with _lock:
        section = {}
        if isinstance(prompt_config, Mapping):
            raw = prompt_config.get("pydantic_ai")
            if isinstance(raw, Mapping):
                section = dict(raw)
        cfg = PydanticAIConfig.from_mapping(section)
        if _agent is None or _config != cfg:
            _agent = _build_agent(cfg)
            _config = cfg
        return _agent, cfg


def orchestrate_pydantic_ai_query(
    buffer: Any,
    query: str,
    *,
    prompt_config: Mapping[str, Any] | None = None,
    on_phase: Callable[[str, int], None] | None = None,
    mock_handlers: dict[str, Callable[..., str]] | None = None,
    cancel_event: Any | None = None,
) -> OrchestrationResult:
    """Run one user turn through Pydantic AI with native tools + conversation memory."""
    from pydantic_ai import Conversation
    from pydantic_ai.usage import UsageLimits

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
            prompt_version="pydantic_ai",
        )

    try:
        agent, cfg = get_or_create_pydantic_agent(prompt_config)
    except Exception as exc:  # noqa: BLE001
        return OrchestrationResult(
            ok=False,
            text="",
            reason=str(exc),
            status="",
            iterations=0,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
            phases=tuple(phases),
            prompt_version="pydantic_ai",
        )

    global _conversation, _conversation_id
    with _lock:
        if _conversation is None:
            _conversation = Conversation()
            _conversation_id = str(getattr(_conversation, "conversation_id", "") or uuid.uuid4().hex)
        conv = _conversation
        cid = _conversation_id

    deps = VegaDeps(
        prompt_config=prompt_config,
        mock_handlers=mock_handlers,
        original_user_text=cleaned,
    )
    limits = UsageLimits(
        request_limit=cfg.max_requests,
        tool_calls_limit=cfg.max_tool_calls,
    )
    _phase("pydantic_ai_start")
    prior_messages = list(getattr(conv, "messages", []) or [])
    try:
        # message_history reliably carries tool calls/results across turns.
        result = agent.run_sync(
            cleaned,
            message_history=prior_messages or None,
            conversation_id=cid or None,
            deps=deps,
            usage_limits=limits,
            timeout=cfg.timeout_seconds,
        )
        with _lock:
            _conversation = result.conversation or Conversation(
                messages=list(result.all_messages()),
                conversation_id=str(result.conversation_id or cid or uuid.uuid4()),
            )
            _conversation_id = str(
                result.conversation_id
                or getattr(_conversation, "conversation_id", "")
                or cid
            )
            cid = _conversation_id
    except Exception as exc:  # noqa: BLE001
        logger.exception("pydantic_ai run failed")
        return OrchestrationResult(
            ok=False,
            text="",
            reason=f"pydantic_ai failed: {exc}",
            status="",
            iterations=1,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
            phases=tuple(phases),
            prompt_version="pydantic_ai",
            raw={"tool_log": deps.tool_log},
        )

    text = str(result.output or "").strip()
    tool_names = [t[0] for t in deps.tool_log]
    selected = tool_names[-1] if tool_names else "answer"
    log_event(
        "pydantic_ai",
        "pydantic_ai.turn.finished",
        agent_session_id=cid,
        model=cfg.model,
        provider_endpoint=cfg.base_url,
        selected_tool=selected,
        tool_calls=len(deps.tool_log),
        elapsed_ms=round((time.perf_counter() - started) * 1000.0, 1),
    )
    record_vega_turn(cleaned, text)
    return OrchestrationResult(
        ok=bool(text),
        text=text[:8000],
        reason="ok" if text else "empty output",
        status="delegate_to_maestro" if tool_names else "complete",
        iterations=1,
        elapsed_ms=(time.perf_counter() - started) * 1000.0,
        phases=tuple(phases),
        prompt_version="pydantic_ai",
        raw={
            "tool_log": deps.tool_log,
            "conversation_id": cid,
            "usage": str(getattr(result, "usage", "")),
        },
    )


def run_pydantic_turn_for_tests(
    *,
    user_text: str,
    conversation: Any | None = None,
    mock_handlers: dict[str, Callable[..., str]] | None = None,
    prompt_config: Mapping[str, Any] | None = None,
    cfg: PydanticAIConfig | None = None,
) -> dict[str, Any]:
    """Test helper: one turn returning tools + updated conversation."""
    from pydantic_ai import Conversation
    from pydantic_ai.usage import UsageLimits

    config = cfg or PydanticAIConfig()
    agent = _build_agent(config)
    deps = VegaDeps(
        prompt_config=prompt_config,
        mock_handlers=mock_handlers,
        original_user_text=user_text,
    )
    limits = UsageLimits(
        request_limit=config.max_requests,
        tool_calls_limit=config.max_tool_calls,
    )
    prior = list(getattr(conversation, "messages", []) or []) if conversation else []
    result = agent.run_sync(
        user_text,
        message_history=prior or None,
        conversation_id=str(getattr(conversation, "conversation_id", "") or "") or None,
        deps=deps,
        usage_limits=limits,
        timeout=config.timeout_seconds,
    )
    new_conv = result.conversation or Conversation(
        messages=list(result.all_messages()),
        conversation_id=str(result.conversation_id or uuid.uuid4()),
    )
    return {
        "output": str(result.output or ""),
        "tool_log": list(deps.tool_log),
        "conversation": new_conv,
        "conversation_id": str(result.conversation_id or ""),
        "usage": result.usage,
        "message_count": len(result.all_messages()),
    }
