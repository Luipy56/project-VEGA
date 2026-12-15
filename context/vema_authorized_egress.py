"""AuthorizedMaestroEgress — sole outbound Maestro work boundary (VEGA 0.0.130).

All remote ``/vema/v1/work`` and create paths must go through this module.
HttpMaestroClient.work / create_task refuse calls without an authorization token.

Fail-closed: there is no flag that restores unrestricted work.
Read-only ``query`` stays outside this gate.
"""

from __future__ import annotations

import contextvars
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterator, Mapping

_auth_token: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "vema_work_auth_token", default=None
)
_AUTH_SECRET = "vema-authorized-egress-v1"


class VemaUnauthorizedEgress(RuntimeError):
    """Raised when remote Maestro work is attempted without authorization."""


class WorkMode(str, Enum):
    RESOLVE = "resolve"
    CONFIRMED_RESUME = "confirmed_resume"
    CONFIRMED_CREATE = "confirmed_create"
    REJECT = "reject"


@dataclass(frozen=True)
class AuthzContext:
    """Frozen authorization for one MQ turn (or CLI equivalent)."""

    execute_allowed: bool
    mq_request_id: str = ""
    interaction_id: str = ""
    client_request_id: str = ""
    operator_text: str = ""
    forward_prompt: str = ""
    mode: WorkMode = WorkMode.REJECT
    session_ref: str = ""
    prefer: str = ""  # resume | create | ""

    def with_mode(
        self,
        mode: WorkMode,
        *,
        session_ref: str | None = None,
        prefer: str | None = None,
        client_request_id: str | None = None,
        forward_prompt: str | None = None,
    ) -> AuthzContext:
        return AuthzContext(
            execute_allowed=self.execute_allowed,
            mq_request_id=self.mq_request_id,
            interaction_id=self.interaction_id,
            client_request_id=client_request_id
            if client_request_id is not None
            else self.client_request_id,
            operator_text=self.operator_text,
            forward_prompt=forward_prompt
            if forward_prompt is not None
            else self.forward_prompt,
            mode=mode,
            session_ref=self.session_ref
            if session_ref is None
            else (session_ref or "").strip(),
            prefer=self.prefer if prefer is None else (prefer or "").strip(),
        )


@dataclass
class EgressResult:
    ok: bool
    text: str
    reason: str = ""
    action: str = ""
    state: str = ""
    session_ref: str = ""
    request_id: str = ""
    client_request_id: str = ""
    spoke_required: bool = True
    remote_work: bool = False
    raw: dict[str, Any] = field(default_factory=dict)


def assert_work_authorized(*, source: str = "") -> None:
    """Fail closed unless inside AuthorizedMaestroEgress.submit_work."""
    if _auth_token.get() == _AUTH_SECRET:
        return
    raise VemaUnauthorizedEgress(
        "Maestro remote work blocked: missing AuthorizedMaestroEgress token "
        f"(source={source or 'HttpMaestroClient'}). "
        "There is no unsafe bypass flag."
    )


@contextmanager
def _authorization_token() -> Iterator[None]:
    token = _auth_token.set(_AUTH_SECRET)
    try:
        yield
    finally:
        _auth_token.reset(token)


@contextmanager
def allow_authorized_work_for_tests() -> Iterator[None]:
    """Unit tests that exercise HttpMaestroClient with mocks may use this."""
    with _authorization_token():
        yield


def _log(event: str, **fields: Any) -> None:
    try:
        from listen.logging_util import log_event

        log_event("vema", event, level="INFO", **fields)
    except Exception:
        pass


def _faithful_prompt(authz: AuthzContext, fallback: str = "") -> str:
    user = (authz.operator_text or "").strip()
    fwd = (authz.forward_prompt or "").strip()
    if user and len(user) <= 800:
        return user
    if fwd and len(fwd) <= 800:
        return fwd
    return (fallback or fwd or user).strip()


class AuthorizedMaestroEgress:
    """Sole permitted boundary for Maestro work/create."""

    def __init__(self, client: Any, *, vema_cfg: Any = None) -> None:
        self._client = client
        self._cfg = vema_cfg

    def _continuity_on(self) -> bool:
        return bool(getattr(self._cfg, "safe_session_continuity", False))

    def resolve_sessions(self, authz: AuthzContext) -> EgressResult:
        """Read-only discovery. Never POSTs /work.

        Uses verified Maestro metadata. Operator markers (e.g. awhdawd)
        are never session_refs; unresolved markers fail closed.
        """
        _log(
            "vema.authz.resolve",
            mq_request_id=authz.mq_request_id or None,
            execute_allowed=authz.execute_allowed,
        )
        from context.vema_confirmation import (
            filter_candidates_for_operator,
            normalize_session_rows,
            short_confirmation_speech,
            get_confirmation_machine,
        )
        from context.vema_safe_routing import format_pending_confirmation
        from context.vema_session_binding import PendingConfirmation

        try:
            q = self._client.query(op="list_sessions")
        except Exception as exc:  # noqa: BLE001
            return EgressResult(
                ok=False,
                text=(
                    "Maestro session discovery failed. No remote work was started."
                ),
                reason=f"resolve_failed:{exc}",
                spoke_required=True,
                remote_work=False,
            )
        sessions = normalize_session_rows(q)
        matched, marker, fail_reason = filter_candidates_for_operator(
            sessions, operator_text=authz.operator_text or authz.forward_prompt
        )
        if fail_reason == "marker_unresolved":
            msg = (
                f"Operator marker `{marker}` did not match verified Maestro "
                "session metadata. Fail closed; nothing was executed."
            )
            return EgressResult(
                ok=False,
                text=msg,
                reason="marker_unresolved",
                action="rejected",
                state="Rejected",
                spoke_required=True,
                remote_work=False,
                raw={"marker": marker, "sessions": []},
            )
        machine = get_confirmation_machine()
        txn = machine.begin_candidates(
            candidates=matched,
            prompt=_faithful_prompt(authz),
            original_user_text=authz.operator_text,
            marker=marker,
            propose_create=True,
            resolve_request_id=authz.client_request_id,
        )
        pending = PendingConfirmation(
            candidates=list(txn.candidates),
            prompt=txn.prompt,
            original_user_text=txn.original_user_text,
            propose_create=True,
            created_at=txn.created_at,
            resolve_request_id=txn.txn_id,
        )
        text = format_pending_confirmation(pending, es=False)
        return EgressResult(
            ok=True,
            text=text,
            reason="need_confirm",
            action="clarify",
            state="need_confirm",
            spoke_required=True,
            remote_work=False,
            raw={
                "sessions": matched,
                "candidates": txn.structured_candidates(),
                "marker": marker,
                "txn_id": txn.txn_id,
                "spoken_summary": short_confirmation_speech(txn),
            },
        )

    def submit_work(self, authz: AuthzContext) -> EgressResult:
        """Authorized work/create only. Fail closed on Preview or missing confirm."""
        crid = (authz.client_request_id or "").strip() or uuid.uuid4().hex

        if authz.mode == WorkMode.RESOLVE:
            return self.resolve_sessions(authz)

        if authz.mode == WorkMode.REJECT:
            return EgressResult(
                ok=False,
                text="Maestro work was rejected. No remote work was started.",
                reason="authz_rejected",
                spoke_required=True,
                remote_work=False,
            )

        if not authz.execute_allowed:
            _log(
                "vema.authz.preview_blocked",
                mq_request_id=authz.mq_request_id or None,
                mode=authz.mode.value,
            )
            return EgressResult(
                ok=False,
                text=(
                    "Preview mode cannot start Maestro work. "
                    "Switch to Execute and confirm the destination first."
                ),
                reason="preview_blocked",
                spoke_required=True,
                remote_work=False,
            )

        if not self._continuity_on():
            _log(
                "vema.authz.continuity_off",
                mq_request_id=authz.mq_request_id or None,
            )
            return EgressResult(
                ok=False,
                text=(
                    "Maestro delegation is locked until safe session continuity "
                    "is enabled and validated. No remote work was started."
                ),
                reason="safe_continuity_off",
                spoke_required=True,
                remote_work=False,
            )

        prompt = _faithful_prompt(authz)
        if not prompt:
            return EgressResult(
                ok=False,
                text="Maestro work requires a non-empty operator task.",
                reason="empty_prompt",
                spoke_required=True,
                remote_work=False,
            )

        if authz.mode == WorkMode.CONFIRMED_RESUME:
            ref = (authz.session_ref or "").strip()
            if not ref:
                return EgressResult(
                    ok=False,
                    text=(
                        "Confirmed resume requires a validated session_ref. "
                        "No remote work was started."
                    ),
                    reason="missing_session_ref",
                    spoke_required=True,
                    remote_work=False,
                )
            hints = {"prefer": "resume", "resume_only": True}
            return self._post_work(
                authz=authz,
                prompt=prompt,
                client_request_id=crid,
                session_ref=ref,
                hints=hints,
                expected_action="resume",
            )

        if authz.mode == WorkMode.CONFIRMED_CREATE:
            hints = {"prefer": "create"}
            return self._post_work(
                authz=authz,
                prompt=prompt,
                client_request_id=crid,
                session_ref="",
                hints=hints,
                expected_action="create",
            )

        return EgressResult(
            ok=False,
            text="Maestro work mode is not authorized.",
            reason="invalid_mode",
            spoke_required=True,
            remote_work=False,
        )

    def _post_work(
        self,
        *,
        authz: AuthzContext,
        prompt: str,
        client_request_id: str,
        session_ref: str,
        hints: Mapping[str, Any],
        expected_action: str,
    ) -> EgressResult:
        _log(
            "vema.authz.work_submit",
            mq_request_id=authz.mq_request_id or None,
            mode=authz.mode.value,
            prefer=str(hints.get("prefer") or ""),
            has_session_ref=bool(session_ref),
            client_request_id=client_request_id,
        )
        try:
            with _authorization_token():
                resp = self._client.work(
                    prompt=prompt,
                    client_request_id=client_request_id,
                    hints=dict(hints),
                    session_ref=session_ref or None,
                )
        except VemaUnauthorizedEgress:
            raise
        except Exception as exc:  # noqa: BLE001
            return EgressResult(
                ok=False,
                text=(
                    "Maestro work failed before acceptance. "
                    "No unauthorized fallback was attempted."
                ),
                reason=f"work_error:{exc}",
                client_request_id=client_request_id,
                spoke_required=True,
                remote_work=False,
            )

        if not isinstance(resp, dict):
            return EgressResult(
                ok=False,
                text="Maestro returned an invalid work response.",
                reason="bad_response",
                client_request_id=client_request_id,
                spoke_required=True,
                remote_work=False,
            )

        action = str(resp.get("action") or "").strip().casefold()
        state = str(resp.get("state") or resp.get("phase") or "").strip().casefold()
        out_ref = str(resp.get("session_ref") or "").strip()
        rid = str(resp.get("request_id") or "").strip()

        # Fail closed: confirmed resume must never become create.
        if expected_action == "resume" and action == "create":
            _log(
                "vema.authz.resume_became_create",
                level="ERROR",
                client_request_id=client_request_id,
                session_ref=out_ref or None,
            )
            return EgressResult(
                ok=False,
                text=(
                    "Maestro attempted to create a new session during confirmed "
                    "resume. The request was rejected. No continuation was accepted."
                ),
                reason="resume_only_violation",
                action=action,
                state=state,
                session_ref=out_ref,
                request_id=rid,
                client_request_id=client_request_id,
                spoke_required=True,
                remote_work=True,
                raw=dict(resp),
            )

        if expected_action == "resume" and action not in {
            "resume",
            "queue",
            "running",
            "",
        }:
            if state in {"need_clarification", "need_confirm"}:
                return EgressResult(
                    ok=False,
                    text=(
                        "Maestro could not resume the confirmed session. "
                        "No new session was created."
                    ),
                    reason="resume_rejected",
                    action=action,
                    state=state,
                    request_id=rid,
                    client_request_id=client_request_id,
                    spoke_required=True,
                    remote_work=True,
                    raw=dict(resp),
                )

        ack = (
            f"Maestro accepted the request. Request state is {state or action or 'queued'}."
        )
        if rid:
            ack += f" Request id {rid}."
        return EgressResult(
            ok=bool(resp.get("ok", True)),
            text=ack,
            reason="accepted",
            action=action,
            state=state or "running",
            session_ref=out_ref or session_ref,
            request_id=rid,
            client_request_id=client_request_id,
            spoke_required=True,
            remote_work=True,
            raw=dict(resp),
        )


def authz_from_mq_item(
    item: Any,
    *,
    interaction_id: str = "",
    operator_text: str = "",
) -> AuthzContext:
    """Build AuthzContext from a MessageQueue item (execute_allowed frozen)."""
    return AuthzContext(
        execute_allowed=bool(getattr(item, "execute_allowed", False)),
        mq_request_id=str(getattr(item, "request_id", "") or ""),
        interaction_id=interaction_id or "",
        operator_text=operator_text
        or str(getattr(item, "text", "") or ""),
        forward_prompt=operator_text or str(getattr(item, "text", "") or ""),
        mode=WorkMode.REJECT,
    )
