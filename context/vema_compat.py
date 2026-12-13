"""Compatibility adapter for Maestro work resolution responses.

Field names follow Maestro's gateway shape where known; extras are tolerated.
Does not invent endpoints. Used when [vema] smart_session_client is enabled.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Mapping


ResolutionAction = Literal[
    "resume",
    "create",
    "clarify",
    "queue",
    "oneshot",
    "info",
    "status_unavailable",
    "unknown",
]

WorkPhase = Literal[
    "accepted",
    "queued",
    "running",
    "completed",
    "failed",
    "need_clarification",
    "status_unavailable",
    "unknown",
]


@dataclass(frozen=True)
class MaestroWorkResolution:
    """Normalized view of a Maestro /vema/v1/work (or compatible) response."""

    ok: bool
    action: ResolutionAction
    phase: WorkPhase
    message: str
    request_id: str = ""
    session_ref: str = ""
    thread_id: int | None = None
    candidates: tuple[dict[str, Any], ...] = ()
    raw: dict[str, Any] | None = None


def _as_dict(obj: Any) -> dict[str, Any]:
    if isinstance(obj, Mapping):
        return dict(obj)
    return {}


def parse_maestro_work_response(raw: Any) -> MaestroWorkResolution:
    """Parse Maestro work JSON into a stable VEGA structure.

    Accepts current gateway fields (ok/action/state/message/request_id/data)
    and forward-compatible aliases (session_ref, phase, candidates).
    """
    data = _as_dict(raw)
    nested = _as_dict(data.get("data"))
    ok = bool(data.get("ok", True))
    action_s = str(data.get("action") or nested.get("action") or "").strip().casefold()
    state_s = str(
        data.get("state") or data.get("phase") or nested.get("state") or ""
    ).strip().casefold()
    message = str(data.get("message") or nested.get("message") or "").strip()
    request_id = str(
        data.get("request_id")
        or nested.get("request_id")
        or data.get("client_request_id")
        or ""
    ).strip()
    session_ref = str(
        data.get("session_ref")
        or nested.get("session_ref")
        or data.get("ref")
        or nested.get("ref")
        or ""
    ).strip()
    tid_raw = data.get("thread_id", nested.get("thread_id"))
    thread_id: int | None
    try:
        thread_id = int(tid_raw) if tid_raw is not None else None
    except (TypeError, ValueError):
        thread_id = None

    # Maestro v0.6.35: clarify_options at top level; candidates may also nest.
    cands_raw = (
        data.get("clarify_options")
        or nested.get("clarify_options")
        or data.get("candidates")
        or nested.get("candidates")
        or []
    )
    candidates: list[dict[str, Any]] = []
    if isinstance(cands_raw, list):
        for item in cands_raw:
            if isinstance(item, Mapping):
                candidates.append(dict(item))

    action: ResolutionAction
    if action_s in {
        "resume",
        "create",
        "clarify",
        "queue",
        "oneshot",
        "info",
        "status_unavailable",
    }:
        action = action_s  # type: ignore[assignment]
    else:
        action = "unknown"

    phase: WorkPhase
    if state_s in {"status_unavailable"} or action == "status_unavailable":
        # Resolver failure — never treat as permission to create.
        phase = "status_unavailable"
        action = "status_unavailable"
        ok = False
    elif state_s in {"need_clarification", "clarify"} or action == "clarify":
        phase = "need_clarification"
    elif state_s in {"queued", "queue"}:
        phase = "queued"
    elif state_s in {"running", "accepted", "started"}:
        # Gateway often returns accepted/running while Cursor works.
        phase = "running" if state_s == "running" else "accepted"
    elif state_s in {"completed", "complete", "done"}:
        phase = "completed"
    elif state_s in {"failed", "error"} or not ok:
        phase = "failed"
    else:
        phase = "unknown"

    return MaestroWorkResolution(
        ok=ok,
        action=action,
        phase=phase,
        message=message,
        request_id=request_id,
        session_ref=session_ref,
        thread_id=thread_id,
        candidates=tuple(candidates),
        raw=data,
    )


def user_message_for_resolution(res: MaestroWorkResolution, *, es: bool = False) -> str:
    """Truthful operator-facing text: never present accept as complete."""
    action = res.action
    phase = res.phase
    msg = res.message or ""
    if phase == "status_unavailable" or action == "status_unavailable":
        if es:
            return (
                "Maestro no pudo resolver la sesión ahora "
                f"(status_unavailable). {msg or 'No creo una tarea nueva.'}"
            ).strip()[:800]
        return (
            "Maestro could not resolve a session now "
            f"(status_unavailable). {msg or 'I will not create a new task.'}"
        ).strip()[:800]
    if phase == "need_clarification" or action == "clarify":
        if es:
            return (
                f"Maestro necesita aclaración ({action}). {msg or 'Elige una opción.'}"
            )[:800]
        return (
            f"Maestro needs clarification ({action}). {msg or 'Choose an option.'}"
        )[:800]
    if phase == "completed":
        if es:
            return f"Maestro completó ({action}). {msg}".strip()[:800]
        return f"Maestro completed ({action}). {msg}".strip()[:800]
    if phase == "failed":
        if es:
            return f"Maestro falló ({action}). {msg}".strip()[:800]
        return f"Maestro failed ({action}). {msg}".strip()[:800]
    if phase == "queued":
        if es:
            return (
                f"Maestro aceptó y encoló ({action}) — aún no está completo. {msg}"
            ).strip()[:800]
        return (
            f"Maestro accepted and queued ({action}) — not complete yet. {msg}"
        ).strip()[:800]
    # accepted / running / unknown — request state, never project findings
    if es:
        base = (
            f"Maestro aceptó el trabajo ({action}). "
            f"Estado de la solicitud: `{phase}`. "
            "Esto describe la solicitud, no el estado verificado del proyecto."
        )
        return f"{base} {msg}".strip()[:800]
    base = (
        f"Maestro accepted the work request ({action}). "
        f"Request state: `{phase}`. "
        "This describes the request, not verified project findings."
    )
    return f"{base} {msg}".strip()[:800]
