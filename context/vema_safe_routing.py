"""Safe VEMA session continuity (VEGA 0.0.128).

Feature-flagged. When enabled:

* Model-supplied ``session_ref`` and ``force_create`` are ignored.
* Only a user-confirmed SessionBindingStore binding may authorize resume.
* First contact / switch uses resolve → user confirmation → execute.
* MRU cache is never treated as a confirmed binding.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass
from typing import Any, Mapping

from context.vema_session_binding import (
    PendingConfirmation,
    SessionBinding,
    SessionBindingStore,
    get_session_binding_store,
)

# Voice / short confirmations (Castilian + English). Not routing authority.
_CONFIRM_YES = re.compile(
    r"^\s*(yes|y|ok|okay|sure|confirm|sí|si|vale|confirmo|adelante|esa|ese|that one)\s*"
    r"([1-9]|one|two|three|uno|dos|tres)?\s*[.!]?\s*$",
    re.IGNORECASE,
)
_CONFIRM_CREATE = re.compile(
    r"^\s*(create|new|nueva|nuevo|crea|crear)\b",
    re.IGNORECASE,
)
_CONFIRM_NO = re.compile(
    r"^\s*(no|cancel|cancela|cancelar|stop|para)\s*[.!]?\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SanitizedWorkIntent:
    """Work fields after stripping untrusted model routing knobs."""

    prompt: str
    model_session_ref_ignored: str
    model_force_create_ignored: bool
    client_request_id: str


def safe_session_continuity_enabled(vema_cfg: Any) -> bool:
    return bool(getattr(vema_cfg, "safe_session_continuity", False))


def sanitize_model_work_args(
    *,
    prompt: str,
    session_ref: str = "",
    force_create: bool = False,
    client_request_id: str = "",
) -> SanitizedWorkIntent:
    """Drop model routing authority. Always call before gated work."""
    return SanitizedWorkIntent(
        prompt=(prompt or "").strip(),
        model_session_ref_ignored=(session_ref or "").strip(),
        model_force_create_ignored=bool(force_create),
        client_request_id=(client_request_id or "").strip() or uuid.uuid4().hex,
    )


def parse_user_confirmation(text: str) -> tuple[str, int | None]:
    """Return (decision, ordinal) where decision is yes|no|create|none."""
    raw = (text or "").strip()
    if not raw:
        return "none", None
    if _CONFIRM_NO.match(raw):
        return "no", None
    if _CONFIRM_CREATE.match(raw):
        return "create", None
    m = _CONFIRM_YES.match(raw)
    if m:
        ord_raw = (m.group(2) or "").strip().casefold()
        ordinal = None
        if ord_raw in {"1", "one", "uno"}:
            ordinal = 1
        elif ord_raw in {"2", "two", "dos"}:
            ordinal = 2
        elif ord_raw in {"3", "three", "tres"}:
            ordinal = 3
        elif ord_raw.isdigit():
            ordinal = int(ord_raw)
        return "yes", ordinal
    return "none", None


def candidate_ref(cand: Mapping[str, Any]) -> str:
    for key in ("ref", "session_ref", "sessionRef"):
        val = str(cand.get(key) or "").strip()
        if val:
            return val
    return ""


def format_pending_confirmation(pending: PendingConfirmation, *, es: bool = False) -> str:
    lines: list[str] = []
    if es:
        lines.append(
            "Antes de enviar trabajo a Maestro, confirma el destino. "
            "No he ejecutado nada todavía."
        )
    else:
        lines.append(
            "Confirm the Maestro destination before any work runs. "
            "Nothing has been executed yet."
        )
    for i, cand in enumerate(pending.candidates[:5], start=1):
        ref = candidate_ref(cand)
        project = str(cand.get("project_id") or cand.get("project") or "").strip()
        title = str(
            cand.get("title")
            or cand.get("thread_title")
            or cand.get("topic")
            or cand.get("label")
            or ""
        ).strip()
        bit = f"{i}. {title or '(untitled)'}"
        if project:
            bit += f" · project `{project}`"
        if ref:
            bit += f" · ref `{ref[:16]}…`" if len(ref) > 16 else f" · ref `{ref}`"
        lines.append(bit)
    if pending.propose_create:
        if es:
            lines.append(
                "Di **crear** para una sesión nueva, o el número / **sí** para reanudar."
            )
        else:
            lines.append(
                "Say **create** for a new session, or a number / **yes** to resume."
            )
    else:
        if es:
            lines.append("Di **sí** o el número de la opción.")
        else:
            lines.append("Say **yes** or the option number.")
    return "\n".join(lines)


def build_pending_from_query(
    *,
    sessions_payload: Any,
    prompt: str,
    original_user_text: str,
) -> PendingConfirmation:
    """Turn a read-only list_sessions / clarify-shaped payload into pending."""
    candidates: list[dict[str, Any]] = []
    raw = sessions_payload
    if isinstance(raw, dict):
        for key in ("sessions", "items", "candidates", "clarify_options", "data"):
            block = raw.get(key)
            if key == "data" and isinstance(block, dict):
                block = block.get("sessions") or block.get("items") or block.get(
                    "candidates"
                )
            if isinstance(block, list):
                for item in block:
                    if isinstance(item, dict):
                        candidates.append(dict(item))
                if candidates:
                    break
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                candidates.append(dict(item))
    # Normalize refs
    norm: list[dict[str, Any]] = []
    for c in candidates[:8]:
        ref = candidate_ref(c)
        if not ref and not c.get("project_id"):
            continue
        row = dict(c)
        if ref:
            row["ref"] = ref
            row["session_ref"] = ref
        norm.append(row)
    return PendingConfirmation(
        candidates=norm,
        prompt=prompt,
        original_user_text=original_user_text,
        propose_create=True,
        created_at=time.time(),
    )


@dataclass
class SafeRoutingDecision:
    """What the gated work path should do next."""

    action: str  # execute_resume | execute_create | need_resolve | need_confirm | rejected | cancelled
    binding: SessionBinding | None = None
    pending: PendingConfirmation | None = None
    message: str = ""
    client_request_id: str = ""
    ignored_model_session_ref: str = ""
    ignored_model_force_create: bool = False


def decide_safe_work(
    *,
    store: SessionBindingStore,
    prompt: str,
    original_user_text: str,
    model_session_ref: str = "",
    model_force_create: bool = False,
    client_request_id: str = "",
    es: bool = False,
) -> SafeRoutingDecision:
    """Pure decision helper for resolve → confirm → execute."""
    sanitized = sanitize_model_work_args(
        prompt=prompt,
        session_ref=model_session_ref,
        force_create=model_force_create,
        client_request_id=client_request_id,
    )
    crid = sanitized.client_request_id
    ignored_ref = sanitized.model_session_ref_ignored
    ignored_fc = sanitized.model_force_create_ignored

    # Pending confirmation takes priority over active binding for short answers.
    pending = store.get_pending()
    decision, ordinal = parse_user_confirmation(original_user_text)
    if pending is not None and decision != "none":
        if decision == "no":
            store.clear_pending()
            return SafeRoutingDecision(
                action="cancelled",
                message="Cancelled. No Maestro work was started."
                if not es
                else "Cancelado. No se ha enviado trabajo a Maestro.",
                client_request_id=crid,
                ignored_model_session_ref=ignored_ref,
                ignored_model_force_create=ignored_fc,
            )
        if decision == "create":
            binding = store.confirm(
                session_ref="",
                label="new session",
                mode="create",
                client_request_id=crid,
            )
            return SafeRoutingDecision(
                action="execute_create",
                binding=binding,
                message="Creating a new Maestro session after confirmation.",
                client_request_id=crid,
                ignored_model_session_ref=ignored_ref,
                ignored_model_force_create=ignored_fc,
            )
        # yes / ordinal
        idx = (ordinal or 1) - 1
        if idx < 0 or idx >= len(pending.candidates):
            return SafeRoutingDecision(
                action="need_confirm",
                pending=pending,
                message=format_pending_confirmation(pending, es=es),
                client_request_id=crid,
                ignored_model_session_ref=ignored_ref,
                ignored_model_force_create=ignored_fc,
            )
        cand = pending.candidates[idx]
        ref = candidate_ref(cand)
        if not ref:
            return SafeRoutingDecision(
                action="rejected",
                message="Selected option has no Maestro session_ref.",
                client_request_id=crid,
                ignored_model_session_ref=ignored_ref,
                ignored_model_force_create=ignored_fc,
            )
        binding = store.confirm(
            session_ref=ref,
            project_id=str(cand.get("project_id") or cand.get("project") or ""),
            label=str(cand.get("label") or cand.get("title") or ""),
            thread_title=str(cand.get("thread_title") or cand.get("title") or ""),
            mode="resume",
            client_request_id=crid,
        )
        return SafeRoutingDecision(
            action="execute_resume",
            binding=binding,
            message="Resuming confirmed Maestro session.",
            client_request_id=crid,
            ignored_model_session_ref=ignored_ref,
            ignored_model_force_create=ignored_fc,
        )

    if pending is not None:
        # 0.0.131: non-confirm utterances do not clear pending; host chat is
        # independent. Tool path still surfaces need_confirm (no execute).
        return SafeRoutingDecision(
            action="need_confirm",
            pending=pending,
            message=format_pending_confirmation(pending, es=es),
            client_request_id=crid,
            ignored_model_session_ref=ignored_ref,
            ignored_model_force_create=ignored_fc,
        )

    active = store.get_active()
    if active is not None and active.mode == "create" and not active.session_ref:
        # Should not linger; treat as need create execute once.
        return SafeRoutingDecision(
            action="execute_create",
            binding=active,
            client_request_id=crid,
            ignored_model_session_ref=ignored_ref,
            ignored_model_force_create=ignored_fc,
        )
    if active is not None and active.session_ref:
        return SafeRoutingDecision(
            action="execute_resume",
            binding=active,
            client_request_id=crid,
            ignored_model_session_ref=ignored_ref,
            ignored_model_force_create=ignored_fc,
        )

    # No binding: resolve only (caller must run read-only query and set_pending).
    return SafeRoutingDecision(
        action="need_resolve",
        message="No confirmed Maestro session. Resolving candidates without executing."
        if not es
        else "No hay sesión confirmada. Resolviendo destinos sin ejecutar.",
        client_request_id=crid,
        ignored_model_session_ref=ignored_ref,
        ignored_model_force_create=ignored_fc,
    )


def assert_model_cannot_route(
    *,
    model_session_ref: str,
    model_force_create: bool,
    used_session_ref: str | None,
    used_prefer_create: bool,
) -> None:
    """Test helper: used routing must not equal untrusted model inputs."""
    ms = (model_session_ref or "").strip()
    if ms and used_session_ref and ms == used_session_ref:
        # Only legal if the same ref was previously user-confirmed in the store.
        store = get_session_binding_store()
        active = store.get_active()
        if active is None or active.session_ref != ms:
            raise AssertionError("model session_ref must not authorize routing")
    if model_force_create and used_prefer_create:
        store = get_session_binding_store()
        active = store.get_active()
        if active is None or active.mode != "create":
            raise AssertionError("model force_create must not authorize create")


def reject_marker_as_session_ref(value: str) -> bool:
    """True when value looks like an operator marker, not an opaque vs_ ref."""
    ref = (value or "").strip()
    if not ref:
        return False
    if ref.startswith("vs_"):
        return False
    # Bare tokens / acceptance markers are not Maestro refs.
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{2,31}", ref):
        return True
    return False
