"""Host-boundary VEMA tools for the Agent Local harness.

Agent Local runs in ``--mode ask`` (no shell/edit). The model returns a JSON
action; VEGA Python executes only these tools via the existing VEMA client.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from dataclasses import dataclass
from typing import Any, Literal, Mapping

from context.vema_clarify import (
    PendingClarification,
    set_pending_clarification,
)
from context.vema_compat import (
    parse_maestro_work_response,
    user_message_for_resolution,
)
from context.vema_session_cache import get_maestro_session_cache
from context.vema_session_binding import get_session_binding_store
from context.vema_safe_routing import (
    build_pending_from_query,
    decide_safe_work,
    format_pending_confirmation,
    safe_session_continuity_enabled,
)

logger = logging.getLogger(__name__)

ToolName = Literal[
    "answer",
    "maestro_work",
    "maestro_request_status",
    "maestro_session_meta",
    "maestro_list_sessions",
    "clarify",
]

VALID_TOOLS = frozenset(
    {
        "answer",
        "maestro_work",
        "maestro_request_status",
        "maestro_session_meta",
        "maestro_list_sessions",
        "clarify",
    }
)

_FENCE_RE = re.compile(
    r"^\s*```(?:json)?\s*(.*?)\s*```\s*$",
    re.IGNORECASE | re.DOTALL,
)


@dataclass(frozen=True)
class AgentLocalAction:
    """Validated decision from Agent Local / Qwen."""

    action: ToolName
    answer: str = ""
    prompt: str = ""
    request_id: str = ""
    client_request_id: str = ""
    session_ref: str = ""
    force_create: bool = False
    raw: dict[str, Any] | None = None


@dataclass(frozen=True)
class ToolExecutionResult:
    ok: bool
    text: str
    reason: str
    selected_tool: str = ""
    client_request_id: str = ""
    maestro_request_id: str = ""
    session_ref: str = ""
    tool_result_state: str = ""
    uncertain: bool = False


def _strip_fence(text: str) -> str:
    raw = (text or "").strip()
    m = _FENCE_RE.match(raw)
    if m:
        return m.group(1).strip()
    return raw


def _extract_json_object(text: str) -> dict[str, Any] | None:
    cleaned = _strip_fence(text)
    if not cleaned:
        return None
    # Prefer whole-string JSON.
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    # Fallback: first {...} block.
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def parse_agent_local_action(text: str) -> AgentLocalAction | None:
    """Parse model output into a tool action. None → treat as plain answer."""
    obj = _extract_json_object(text)
    if obj is None:
        return None
    action = str(obj.get("action") or obj.get("tool") or "").strip().casefold()
    if action not in VALID_TOOLS:
        # Legacy structured status bridge.
        status = str(obj.get("status") or "").strip().casefold()
        if status == "complete" and obj.get("answer"):
            return AgentLocalAction(
                action="answer",
                answer=str(obj.get("answer") or "").strip(),
                raw=obj,
            )
        if status == "delegate_to_maestro":
            req = obj.get("maestro_request")
            if isinstance(req, dict):
                kind = str(req.get("kind") or "").strip().casefold()
                prompt = str(req.get("prompt") or "").strip()
                if kind == "query" and _looks_like_list_sessions(prompt):
                    return AgentLocalAction(
                        action="maestro_list_sessions",
                        prompt=prompt,
                        raw=obj,
                    )
                if prompt:
                    return AgentLocalAction(
                        action="maestro_work",
                        prompt=prompt,
                        session_ref=str(req.get("session_ref") or "").strip(),
                        raw=obj,
                    )
        return None

    answer = str(obj.get("answer") or obj.get("message") or "").strip()
    prompt = str(obj.get("prompt") or obj.get("task") or "").strip()
    request_id = str(obj.get("request_id") or "").strip()
    client_request_id = str(obj.get("client_request_id") or "").strip()
    session_ref = str(obj.get("session_ref") or "").strip()
    force_create = bool(obj.get("force_create") or obj.get("prefer_create"))
    return AgentLocalAction(
        action=action,  # type: ignore[arg-type]
        answer=answer,
        prompt=prompt,
        request_id=request_id,
        client_request_id=client_request_id,
        session_ref=session_ref,
        force_create=force_create,
        raw=obj,
    )


def _looks_like_list_sessions(prompt: str) -> bool:
    p = (prompt or "").casefold()
    cues = (
        "list session",
        "list sessions",
        "lista de sesiones",
        "sesiones activas",
        "active sessions",
        "what sessions",
        "which sessions",
        "cuántas sesiones",
        "how many sessions",
        "catalog project",
        "list projects",
        "lista de proyectos",
    )
    return any(c in p for c in cues)


def _looks_spanish(text: str) -> bool:
    t = (text or "").casefold()
    return any(
        w in t
        for w in (
            " qué ",
            " que ",
            "cómo",
            "como ",
            "maestro",
            "proyecto",
            "sesión",
            "sesion",
            "por favor",
            "revisa",
            "estado",
        )
    )


def execute_agent_local_action(
    action: AgentLocalAction,
    *,
    prompt_config: Mapping[str, Any] | None,
    original_user_text: str = "",
) -> ToolExecutionResult:
    """Execute a validated action at the host boundary."""
    if action.action == "answer" or action.action == "clarify":
        text = action.answer.strip()
        if not text:
            return ToolExecutionResult(
                ok=False,
                text="",
                reason="empty answer",
                selected_tool=action.action,
            )
        return ToolExecutionResult(
            ok=True,
            text=text[:8000],
            reason="ok",
            selected_tool=action.action,
            tool_result_state="answered",
        )

    if action.action == "maestro_list_sessions":
        return _tool_list_sessions(prompt_config, original_user_text=original_user_text)

    if action.action == "maestro_request_status":
        return _tool_request_status(
            prompt_config,
            request_id=action.request_id,
            client_request_id=action.client_request_id,
            original_user_text=original_user_text,
        )

    if action.action == "maestro_session_meta":
        return _tool_session_meta(
            prompt_config,
            session_ref=action.session_ref,
            original_user_text=original_user_text,
        )

    if action.action == "maestro_work":
        from context.local_capability import (
            maestro_work_blocked_for_local,
            unsupported_local_user_message,
        )

        block = maestro_work_blocked_for_local(original_user_text or action.prompt)
        if block:
            msg = unsupported_local_user_message(original_user_text or action.prompt)
            return ToolExecutionResult(
                ok=False,
                text=msg or block,
                reason=block,
                selected_tool="maestro_work",
                tool_result_state="unsupported_local",
            )
        return _tool_maestro_work(
            prompt_config,
            prompt=action.prompt or original_user_text,
            session_ref=action.session_ref,
            force_create=action.force_create,
            original_user_text=original_user_text,
            client_request_id=action.client_request_id,
        )

    return ToolExecutionResult(
        ok=False,
        text="",
        reason=f"unsupported tool {action.action!r}",
        selected_tool=action.action,
    )


def _vema_mapping(prompt_config: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(prompt_config, Mapping):
        return {}
    raw = prompt_config.get("vema")
    if isinstance(raw, Mapping):
        return dict(raw)
    return {}


def _client_or_error(prompt_config: Mapping[str, Any] | None):
    from context.maestro_client import (
        HttpMaestroClient,
        MaestroClientError,
        VemaConfig,
        maestro_client_from_mapping,
    )
    from context.trusted_prompt import capability_facts_from_config

    facts = capability_facts_from_config(prompt_config)
    if not bool(facts.get("vema_enabled")):
        raise MaestroClientError("VEMA disabled in Settings")
    vema_raw = _vema_mapping(prompt_config)
    cfg = VemaConfig.from_mapping(vema_raw)
    if cfg.transport not in {"http", "live", "gateway"} or not cfg.token or not cfg.base_url:
        raise MaestroClientError(
            f"VEMA transport not live (transport={cfg.transport!r})"
        )
    client = maestro_client_from_mapping(vema_raw)
    if not isinstance(client, HttpMaestroClient):
        raise MaestroClientError("expected HttpMaestroClient")
    if not client.ping():
        raise MaestroClientError("Maestro health ping failed")
    return client, cfg


def _tool_list_sessions(
    prompt_config: Mapping[str, Any] | None,
    *,
    original_user_text: str,
) -> ToolExecutionResult:
    from context.maestro_client import MaestroClientError

    es = _looks_spanish(original_user_text)
    try:
        client, _cfg = _client_or_error(prompt_config)
        sessions = client.query(op="list_sessions")
        projects = client.query(op="list_projects")
        sess = (sessions.get("data") or {}).get("sessions") or []
        projs = (projects.get("data") or {}).get("projects") or []
        if es:
            text = (
                f"Maestro: {len(sess)} sesión(es) activas visibles y "
                f"{len(projs)} proyecto(s) en catálogo."
            )
        else:
            text = (
                f"Maestro: {len(sess)} active session(s), "
                f"{len(projs)} catalog project(s)."
            )
        return ToolExecutionResult(
            ok=True,
            text=text,
            reason="ok",
            selected_tool="maestro_list_sessions",
            tool_result_state="listed",
        )
    except MaestroClientError as exc:
        return ToolExecutionResult(
            ok=False,
            text=f"Maestro list_sessions failed: {exc}",
            reason=str(exc),
            selected_tool="maestro_list_sessions",
            tool_result_state="error",
        )


def _tool_request_status(
    prompt_config: Mapping[str, Any] | None,
    *,
    request_id: str,
    client_request_id: str,
    original_user_text: str,
) -> ToolExecutionResult:
    from context.maestro_client import MaestroClientError

    try:
        client, _cfg = _client_or_error(prompt_config)
        rid = (request_id or "").strip()
        crid = (client_request_id or "").strip()
        if not rid and not crid:
            # Fall back to most recent remembered request if any.
            rows = get_maestro_session_cache().list_for_prompt()
            if rows:
                crid = str(rows[0].get("request_id") or "").strip()
        resp = client.request_status(request_id=rid, client_request_id=crid)
        state = str(resp.get("state") or resp.get("status") or "")
        message = str(resp.get("message") or "")[:500]
        text = f"Maestro request status: `{state}`. {message}".strip()
        return ToolExecutionResult(
            ok=True,
            text=text[:800],
            reason="ok",
            selected_tool="maestro_request_status",
            client_request_id=crid,
            maestro_request_id=rid or str(resp.get("request_id") or ""),
            tool_result_state=state or "status",
        )
    except MaestroClientError as exc:
        return ToolExecutionResult(
            ok=False,
            text=f"Maestro request_status failed: {exc}",
            reason=str(exc),
            selected_tool="maestro_request_status",
            tool_result_state="error",
        )


def _tool_session_meta(
    prompt_config: Mapping[str, Any] | None,
    *,
    session_ref: str,
    original_user_text: str,
) -> ToolExecutionResult:
    from context.maestro_client import MaestroClientError

    ref = (session_ref or "").strip()
    if not ref:
        return ToolExecutionResult(
            ok=False,
            text="maestro_session_meta requires session_ref",
            reason="missing session_ref",
            selected_tool="maestro_session_meta",
            tool_result_state="error",
        )
    try:
        client, cfg = _client_or_error(prompt_config)
        # 0.0.129: when continuity is on, only confirmed/pending refs may be queried.
        if safe_session_continuity_enabled(cfg):
            store = get_session_binding_store()
            allowed: set[str] = set()
            active = store.get_active()
            pending = store.get_pending()
            if active and active.session_ref:
                allowed.add(active.session_ref)
            if pending:
                from context.vema_safe_routing import candidate_ref

                for cand in pending.candidates:
                    cr = candidate_ref(cand)
                    if cr:
                        allowed.add(cr)
            if ref not in allowed:
                return ToolExecutionResult(
                    ok=False,
                    text=(
                        "session_ref is not a confirmed or pending Maestro binding. "
                        "No metadata was fetched."
                    ),
                    reason="session_ref_not_bound",
                    selected_tool="maestro_session_meta",
                    session_ref=ref,
                    tool_result_state="rejected",
                )
        resp = client.query(op="session_meta", session_ref=ref)
        data = resp.get("data") if isinstance(resp, dict) else None
        text = json.dumps(data or resp, ensure_ascii=False)[:800]
        return ToolExecutionResult(
            ok=True,
            text=f"Maestro session meta: {text}",
            reason="ok",
            selected_tool="maestro_session_meta",
            session_ref=ref,
            tool_result_state="meta",
        )
    except MaestroClientError as exc:
        return ToolExecutionResult(
            ok=False,
            text=f"Maestro session_meta failed: {exc}",
            reason=str(exc),
            selected_tool="maestro_session_meta",
            session_ref=ref,
            tool_result_state="error",
        )


def _tool_maestro_work(
    prompt_config: Mapping[str, Any] | None,
    *,
    prompt: str,
    session_ref: str,
    force_create: bool,
    original_user_text: str,
    client_request_id: str = "",
) -> ToolExecutionResult:
    from context.maestro_client import MaestroClientError

    prompt_s = (prompt or "").strip()
    if not prompt_s:
        return ToolExecutionResult(
            ok=False,
            text="maestro_work requires a prompt",
            reason="empty prompt",
            selected_tool="maestro_work",
            tool_result_state="error",
        )
    # Guard: never satisfy project investigation via list_sessions.
    if _looks_like_list_sessions(prompt_s) and not any(
        x in prompt_s.casefold()
        for x in ("rtf", "helio", "project", "proyecto", "status", "estado", "check", "revisa")
    ):
        # Explicit list intent only.
        return _tool_list_sessions(prompt_config, original_user_text=original_user_text)

    es = _looks_spanish(original_user_text or prompt_s)
    try:
        client, cfg = _client_or_error(prompt_config)
        client_request_id = (client_request_id or "").strip() or uuid.uuid4().hex

        # --- 0.0.129: confirmation contract is mandatory; no legacy unsafe execute ---
        # Model session_ref / force_create are never routing authority.
        if not safe_session_continuity_enabled(cfg):
            return ToolExecutionResult(
                ok=False,
                text=(
                    "Maestro delegation is locked until safe session continuity "
                    "is enabled. No remote work was started."
                ),
                reason="safe_continuity_off",
                selected_tool="maestro_work",
                client_request_id=client_request_id,
                tool_result_state="safe_continuity_off",
            )

        store = get_session_binding_store()
        # Prefer the operator utterance for Maestro (faithful forwarding).
        forward_prompt = (original_user_text or "").strip() or prompt_s
        decision = decide_safe_work(
            store=store,
            prompt=forward_prompt,
            original_user_text=str(original_user_text or ""),
            model_session_ref=session_ref,
            model_force_create=force_create,
            client_request_id=client_request_id,
            es=False,  # Spoken/product VEMA copy is English-only.
        )
        client_request_id = decision.client_request_id or client_request_id
        if decision.action in {"need_resolve"}:
            # Read-only discovery — never POST /work here.
            # 0.0.131: marker-aware verified metadata; Python confirmation machine.
            from context.vema_confirmation import (
                filter_candidates_for_operator,
                get_confirmation_machine,
                normalize_session_rows,
            )

            q = client.query(op="list_sessions")
            rows = normalize_session_rows(q)
            matched, marker, fail_reason = filter_candidates_for_operator(
                rows, operator_text=str(original_user_text or forward_prompt or "")
            )
            if fail_reason == "marker_unresolved":
                return ToolExecutionResult(
                    ok=False,
                    text=(
                        f"Operator marker `{marker}` did not match verified "
                        "Maestro session metadata. Fail closed; nothing executed."
                    )[:800],
                    reason="marker_unresolved",
                    selected_tool="maestro_work",
                    client_request_id=client_request_id,
                    tool_result_state="rejected",
                )
            machine = get_confirmation_machine()
            machine.begin_candidates(
                candidates=matched,
                prompt=forward_prompt,
                original_user_text=str(original_user_text or ""),
                marker=marker,
                propose_create=True,
                resolve_request_id=client_request_id,
            )
            pending = build_pending_from_query(
                sessions_payload={"sessions": matched},
                prompt=forward_prompt,
                original_user_text=str(original_user_text or ""),
            )
            store.set_pending(pending)
            text = format_pending_confirmation(pending, es=False)
            return ToolExecutionResult(
                ok=True,
                text=text[:800],
                reason="need_confirm",
                selected_tool="maestro_work",
                client_request_id=client_request_id,
                tool_result_state="need_confirm",
                uncertain=True,
            )
        if decision.action == "need_confirm":
            text = decision.message or format_pending_confirmation(
                decision.pending, es=False
            )
            return ToolExecutionResult(
                ok=True,
                text=text[:800],
                reason="need_confirm",
                selected_tool="maestro_work",
                client_request_id=client_request_id,
                tool_result_state="need_confirm",
                uncertain=True,
            )
        if decision.action in {"cancelled", "rejected"}:
            return ToolExecutionResult(
                ok=decision.action == "cancelled",
                text=(decision.message or decision.action)[:800],
                reason=decision.action,
                selected_tool="maestro_work",
                client_request_id=client_request_id,
                tool_result_state=decision.action,
            )
        hints: dict[str, Any] = {}
        ref = ""
        if decision.action == "execute_create":
            hints["prefer"] = "create"
        elif decision.action == "execute_resume" and decision.binding is not None:
            ref = (decision.binding.session_ref or "").strip()
            if not ref:
                return ToolExecutionResult(
                    ok=False,
                    text="Confirmed binding has no session_ref; create was not authorized.",
                    reason="missing_binding_ref",
                    selected_tool="maestro_work",
                    tool_result_state="rejected",
                )
            if decision.binding.project_id:
                hints["project_id"] = decision.binding.project_id
        else:
            return ToolExecutionResult(
                ok=False,
                text="Safe routing rejected Maestro work.",
                reason="safe_routing_block",
                selected_tool="maestro_work",
                tool_result_state="rejected",
            )
        from context.vema_authorized_egress import (
            AuthorizedMaestroEgress,
            AuthzContext,
            WorkMode,
        )

        # Preview is enforced inside egress via execute_allowed on AuthzContext.
        execute_allowed = bool(
            (prompt_config or {}).get("_execute_allowed", True)
        )
        if isinstance(prompt_config, dict):
            execute_allowed = bool(prompt_config.get("_execute_allowed", True))
        mode = WorkMode.CONFIRMED_CREATE if decision.action == "execute_create" else WorkMode.CONFIRMED_RESUME
        authz = AuthzContext(
            execute_allowed=execute_allowed,
            client_request_id=client_request_id,
            operator_text=str(original_user_text or ""),
            forward_prompt=forward_prompt,
            mode=mode,
            session_ref=ref,
            prefer="create" if mode == WorkMode.CONFIRMED_CREATE else "resume",
        )
        eg = AuthorizedMaestroEgress(client, vema_cfg=cfg).submit_work(authz)
        resp = eg.raw if eg.raw else {
            "ok": eg.ok,
            "action": eg.action,
            "state": eg.state or eg.reason,
            "request_id": eg.request_id,
            "session_ref": eg.session_ref,
            "message": eg.text,
        }
        if not eg.ok and not eg.remote_work:
            return ToolExecutionResult(
                ok=False,
                text=eg.text[:800],
                reason=eg.reason,
                selected_tool="maestro_work",
                client_request_id=client_request_id,
                tool_result_state=eg.reason or "rejected",
            )
        if decision.binding is not None and ref:
            store.touch_validated(client_request_id=client_request_id)
        if bool(getattr(cfg, "smart_session_client", False)):
            parsed = parse_maestro_work_response(resp)
            if parsed.session_ref and parsed.action in {"resume", "create", "queue"}:
                get_maestro_session_cache().remember(
                    session_ref=parsed.session_ref,
                    topic=prompt_s[:80],
                    request_id=parsed.request_id or client_request_id,
                )
            if parsed.phase == "need_clarification" or parsed.action == "clarify":
                server_rid = (parsed.request_id or "").strip()
                if server_rid:
                    set_pending_clarification(
                        PendingClarification(
                            request_id=server_rid,
                            prompt=prompt_s,
                            message=parsed.message,
                            candidates=list(parsed.candidates),
                            original_user_text=str(original_user_text or ""),
                        )
                    )
            text = user_message_for_resolution(parsed, es=False)
            return ToolExecutionResult(
                ok=True,
                text=text[:800],
                reason="ok",
                selected_tool="maestro_work",
                client_request_id=client_request_id,
                maestro_request_id=(parsed.request_id or ""),
                session_ref=(parsed.session_ref or ref),
                tool_result_state=str(parsed.phase or parsed.action or "work"),
                uncertain=bool(getattr(parsed, "uncertain", False)),
            )
        state = str(resp.get("state") or "")
        message = str(resp.get("message") or "")
        action = str(resp.get("action") or "")
        # Request state ≠ project state.
        text = (
            f"Maestro accepted the work request ({action or 'work'}). "
            f"Request state: `{state or 'unknown'}`. "
            f"This is the request status, not a verified project finding. "
            f"{message or ''}"
        ).strip()[:800]
        return ToolExecutionResult(
            ok=True,
            text=text,
            reason="ok",
            selected_tool="maestro_work",
            client_request_id=client_request_id,
            maestro_request_id=str(resp.get("request_id") or ""),
            session_ref=ref,
            tool_result_state=state or "work",
        )
    except MaestroClientError as exc:
        return ToolExecutionResult(
            ok=False,
            text=f"Maestro work failed: {exc}",
            reason=str(exc),
            selected_tool="maestro_work",
            tool_result_state="error",
        )
