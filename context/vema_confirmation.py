"""Python-owned VEMA confirmation state machine (VEGA 0.0.131).

Confirmation is never delegated to Qwen or Laya. The host owns:

* candidate discovery (selection set)
* explicit Confirm / Reject
* confirmed session binding
* one-shot authorization to execute remote work

Ordinary chat stays independent while a VEMA transaction is pending.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Mapping

from context.vema_session_binding import (
    PendingConfirmation,
    SessionBinding,
    SessionBindingStore,
    get_session_binding_store,
)
from context.vema_safe_routing import (
    candidate_ref,
    format_pending_confirmation,
    parse_user_confirmation,
)


class ConfirmationPhase(str, Enum):
    IDLE = "idle"
    CANDIDATES_PENDING = "candidates_pending"
    SELECTED = "selected"
    BOUND = "bound"
    EXECUTE_AUTHORIZED = "execute_authorized"


# Operator test markers must never be treated as opaque session refs.
_MARKER_TOKEN_RE = re.compile(r"\b([a-z]{4,24})\b", re.IGNORECASE)
_MARKER_STOP = frozenset(
    {
        "with",
        "this",
        "that",
        "from",
        "into",
        "about",
        "please",
        "continue",
        "resume",
        "check",
        "latest",
        "tests",
        "maestro",
        "session",
        "sessions",
        "create",
        "confirm",
        "reject",
        "cancel",
        "yes",
        "okay",
        "sure",
        "work",
        "help",
        "what",
        "when",
        "where",
        "which",
        "have",
        "been",
        "will",
        "would",
        "could",
        "should",
        "vega",
        "vema",
        "open",
        "cloud",
        "project",
        "marker",
        "thread",
        "discord",
        "cursor",
    }
)


@dataclass
class ExecuteAuthorization:
    """One-shot ticket bound to exact operation + destination."""

    ticket_id: str
    mode: str  # resume | create
    session_ref: str
    mq_request_id: str = ""
    operator_text: str = ""
    forward_prompt: str = ""
    created_at: float = 0.0
    consumed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ConfirmationTransaction:
    """Host-owned pending VEMA confirmation (not LLM state)."""

    txn_id: str
    phase: str = ConfirmationPhase.IDLE.value
    candidates: list[dict[str, Any]] = field(default_factory=list)
    selected_index: int | None = None
    prompt: str = ""
    original_user_text: str = ""
    propose_create: bool = True
    resolve_request_id: str = ""
    marker: str = ""
    created_at: float = 0.0
    execute_auth: ExecuteAuthorization | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d

    def structured_candidates(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for i, cand in enumerate(self.candidates[:8], start=1):
            ref = candidate_ref(cand)
            rows.append(
                {
                    "index": i,
                    "ref": ref,
                    "session_ref": ref,
                    "project_id": str(
                        cand.get("project_id") or cand.get("project") or ""
                    ).strip(),
                    "title": str(
                        cand.get("title")
                        or cand.get("thread_title")
                        or cand.get("thread_name")
                        or cand.get("topic")
                        or cand.get("label")
                        or ""
                    ).strip(),
                    "host": str(cand.get("host") or "").strip(),
                    "status": str(cand.get("status") or "").strip(),
                    "selected": self.selected_index == (i - 1),
                }
            )
        return rows


@dataclass(frozen=True)
class ConfirmationHandleResult:
    """Result of a host-handled confirm/reject/select turn."""

    action: str  # cancelled | need_confirm | bound | execute_resume | execute_create | rejected | marker_unresolved
    message: str
    spoken_summary: str
    phase: str
    txn: ConfirmationTransaction | None = None
    binding: SessionBinding | None = None
    candidates: list[dict[str, Any]] = field(default_factory=list)
    skip_speech: bool = False
    release_mq: bool = True
    execute_authorized: bool = False


def extract_operator_marker(text: str) -> str:
    """Return a likely operator test marker (e.g. awhdawd), else empty.

    Markers are never session_refs. Exact Maestro metadata must resolve them.
    """
    raw = (text or "").strip()
    if not raw:
        return ""
    # Prefer explicit forms.
    m = re.search(
        r"\b(?:marker|code|tag)\s*[:=]?\s*([a-z0-9_-]{3,32})\b",
        raw,
        re.IGNORECASE,
    )
    if m:
        tok = m.group(1).strip()
        if tok.casefold() not in _MARKER_STOP and not tok.startswith("vs_"):
            return tok
    # Known acceptance marker.
    if re.search(r"\bawhdawd\b", raw, re.IGNORECASE):
        return "awhdawd"
    # Single odd token heuristic: uncommon lowercase alphabet word ≥6.
    hits = []
    for tok in _MARKER_TOKEN_RE.findall(raw):
        low = tok.casefold()
        if low in _MARKER_STOP or low.startswith("vs_"):
            continue
        if len(low) >= 6 and low.isalpha():
            hits.append(tok)
    if len(hits) == 1:
        return hits[0]
    return ""


def session_has_verified_meta(item: Mapping[str, Any]) -> bool:
    """Require Maestro-returned opaque ref plus a real title or project."""
    ref = candidate_ref(item)
    if not ref or not ref.startswith("vs_"):
        return False
    title = str(
        item.get("title")
        or item.get("thread_title")
        or item.get("thread_name")
        or item.get("topic")
        or item.get("label")
        or ""
    ).strip()
    project = str(item.get("project_id") or item.get("project") or "").strip()
    if title.casefold() in {"", "(untitled)", "untitled", "none"}:
        title = ""
    return bool(title or project)


def marker_matches_session(item: Mapping[str, Any], marker: str) -> bool:
    """Exact / whole-token match on verified metadata fields only."""
    want = (marker or "").strip().casefold()
    if not want:
        return False
    if not session_has_verified_meta(item):
        return False
    fields = [
        str(item.get("title") or ""),
        str(item.get("thread_title") or ""),
        str(item.get("thread_name") or ""),
        str(item.get("topic") or ""),
        str(item.get("label") or ""),
    ]
    for field in fields:
        f = field.strip()
        if not f:
            continue
        if f.casefold() == want:
            return True
        # Whole-token containment (marker is not the opaque ref).
        parts = re.split(r"[^\w]+", f.casefold())
        if want in parts:
            return True
    return False


def normalize_session_rows(payload: Any) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    raw = payload
    if isinstance(raw, dict):
        data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
        block = None
        if isinstance(data, dict):
            block = (
                data.get("sessions")
                or data.get("items")
                or data.get("candidates")
                or data.get("clarify_options")
            )
        if isinstance(block, list):
            for item in block:
                if isinstance(item, dict):
                    candidates.append(dict(item))
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                candidates.append(dict(item))
    norm: list[dict[str, Any]] = []
    for c in candidates:
        ref = candidate_ref(c)
        row = dict(c)
        if ref:
            row["ref"] = ref
            row["session_ref"] = ref
        # Promote thread_name into title when missing.
        if not str(row.get("title") or "").strip():
            tn = str(row.get("thread_name") or row.get("thread_title") or "").strip()
            if tn:
                row["title"] = tn
        norm.append(row)
    return norm


def filter_candidates_for_operator(
    sessions: list[dict[str, Any]],
    *,
    operator_text: str,
) -> tuple[list[dict[str, Any]], str, str]:
    """Return (candidates, marker, fail_reason).

    Fail closed when a marker is present but no verified Maestro metadata matches.
    Never treat the marker string as session_ref.
    """
    marker = extract_operator_marker(operator_text)
    verified = [s for s in sessions if session_has_verified_meta(s)]
    if marker:
        matched = [s for s in verified if marker_matches_session(s, marker)]
        if not matched:
            return [], marker, "marker_unresolved"
        return matched[:8], marker, ""
    # No marker: only verified rows (drop untitled / ref-less noise).
    return verified[:8], "", ""


def short_confirmation_speech(txn: ConfirmationTransaction | None, *, n: int = 0) -> str:
    count = n or (len(txn.candidates) if txn else 0)
    if count <= 0:
        return (
            "No verified Maestro session matched. "
            "Nothing was executed. Confirm or reject in Aqua when candidates appear."
        )
    if count == 1:
        title = ""
        if txn and txn.candidates:
            title = str(
                txn.candidates[0].get("title")
                or txn.candidates[0].get("thread_name")
                or ""
            ).strip()
        bit = f" titled {title}" if title else ""
        return (
            f"I found one Maestro session{bit}. "
            "Confirm or reject in Aqua. Nothing was executed."
        )
    return (
        f"I found {count} Maestro sessions. "
        "Confirm the destination in Aqua. Nothing was executed."
    )


class VemaConfirmationMachine:
    """Process-wide confirmation owner (thread-safe)."""

    def __init__(self, store: SessionBindingStore | None = None) -> None:
        self._lock = threading.RLock()
        self._store = store or get_session_binding_store()
        self._txn: ConfirmationTransaction | None = None

    @property
    def store(self) -> SessionBindingStore:
        return self._store

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            txn = self._txn
            pending = self._store.get_pending()
            active = self._store.get_active()
            return {
                "phase": (txn.phase if txn else ConfirmationPhase.IDLE.value),
                "txn_id": (txn.txn_id if txn else ""),
                "pending": bool(pending or (txn and txn.phase
                    in {
                        ConfirmationPhase.CANDIDATES_PENDING.value,
                        ConfirmationPhase.SELECTED.value,
                    })),
                "candidates": (txn.structured_candidates() if txn else []),
                "selected_index": (txn.selected_index if txn else None),
                "marker": (txn.marker if txn else ""),
                "active_session_ref": (active.session_ref if active else ""),
                "propose_create": bool(txn.propose_create) if txn else False,
            }

    def clear(self) -> None:
        with self._lock:
            self._txn = None
            self._store.clear_pending()

    def reject(self) -> ConfirmationHandleResult:
        with self._lock:
            self._txn = None
            self._store.clear_pending()
            msg = "Rejected. No Maestro work was started."
            return ConfirmationHandleResult(
                action="cancelled",
                message=msg,
                spoken_summary="Confirmation rejected. No Maestro work was started.",
                phase=ConfirmationPhase.IDLE.value,
                candidates=[],
                skip_speech=False,
                release_mq=True,
            )

    def begin_candidates(
        self,
        *,
        candidates: list[dict[str, Any]],
        prompt: str,
        original_user_text: str,
        marker: str = "",
        propose_create: bool = True,
        resolve_request_id: str = "",
    ) -> ConfirmationTransaction:
        txn = ConfirmationTransaction(
            txn_id=uuid.uuid4().hex,
            phase=ConfirmationPhase.CANDIDATES_PENDING.value,
            candidates=[dict(c) for c in candidates],
            selected_index=None,
            prompt=(prompt or "").strip(),
            original_user_text=(original_user_text or "").strip(),
            propose_create=bool(propose_create),
            resolve_request_id=(resolve_request_id or "").strip(),
            marker=(marker or "").strip(),
            created_at=time.time(),
        )
        pending = PendingConfirmation(
            candidates=list(txn.candidates),
            prompt=txn.prompt,
            original_user_text=txn.original_user_text,
            propose_create=txn.propose_create,
            created_at=txn.created_at,
            resolve_request_id=txn.resolve_request_id or txn.txn_id,
        )
        with self._lock:
            self._txn = txn
            self._store.set_pending(pending)
        return txn

    def select_candidate(self, index_1based: int) -> ConfirmationHandleResult:
        with self._lock:
            txn = self._txn
            if txn is None or not txn.candidates:
                return ConfirmationHandleResult(
                    action="rejected",
                    message="No pending Maestro candidates to select.",
                    spoken_summary="No pending Maestro confirmation.",
                    phase=ConfirmationPhase.IDLE.value,
                    skip_speech=False,
                    release_mq=True,
                )
            idx = int(index_1based) - 1
            if idx < 0 or idx >= len(txn.candidates):
                return ConfirmationHandleResult(
                    action="need_confirm",
                    message=format_pending_confirmation(
                        PendingConfirmation(
                            candidates=txn.candidates,
                            prompt=txn.prompt,
                            original_user_text=txn.original_user_text,
                            propose_create=txn.propose_create,
                        ),
                        es=False,
                    ),
                    spoken_summary=short_confirmation_speech(txn),
                    phase=txn.phase,
                    txn=txn,
                    candidates=txn.structured_candidates(),
                    release_mq=True,
                )
            txn.selected_index = idx
            txn.phase = ConfirmationPhase.SELECTED.value
            self._txn = txn
            # Keep store pending until Confirm binds.
            cand = txn.candidates[idx]
            title = str(cand.get("title") or cand.get("thread_name") or "").strip()
            msg = (
                f"Selected option {index_1based}"
                + (f": {title}" if title else "")
                + ". Press Confirm to bind, or Reject to cancel. Nothing executed."
            )
            return ConfirmationHandleResult(
                action="need_confirm",
                message=msg,
                spoken_summary=(
                    f"Selected option {index_1based}. Confirm to bind. Nothing was executed."
                ),
                phase=txn.phase,
                txn=txn,
                candidates=txn.structured_candidates(),
                release_mq=True,
            )

    def confirm(
        self,
        *,
        ordinal: int | None = None,
        create: bool = False,
        execute_allowed: bool = False,
        mq_request_id: str = "",
        client_request_id: str = "",
    ) -> ConfirmationHandleResult:
        """Bind selected/ordinal candidate. Optionally issue execute authorization."""
        with self._lock:
            txn = self._txn
            pending = self._store.get_pending()
            if create:
                binding = self._store.confirm(
                    session_ref="",
                    label="new session",
                    mode="create",
                    client_request_id=client_request_id,
                )
                auth = None
                if execute_allowed:
                    auth = ExecuteAuthorization(
                        ticket_id=uuid.uuid4().hex,
                        mode="create",
                        session_ref="",
                        mq_request_id=mq_request_id,
                        operator_text=(txn.original_user_text if txn else ""),
                        forward_prompt=(txn.prompt if txn else ""),
                        created_at=time.time(),
                    )
                if txn is not None:
                    txn.phase = (
                        ConfirmationPhase.EXECUTE_AUTHORIZED.value
                        if auth
                        else ConfirmationPhase.BOUND.value
                    )
                    txn.execute_auth = auth
                    self._txn = txn
                else:
                    self._txn = ConfirmationTransaction(
                        txn_id=uuid.uuid4().hex,
                        phase=(
                            ConfirmationPhase.EXECUTE_AUTHORIZED.value
                            if auth
                            else ConfirmationPhase.BOUND.value
                        ),
                        execute_auth=auth,
                        created_at=time.time(),
                    )
                return ConfirmationHandleResult(
                    action="execute_create" if auth else "bound",
                    message="Creating a new Maestro session after confirmation."
                    if auth
                    else "New Maestro session binding confirmed. Enable Execute to run work.",
                    spoken_summary=(
                        "Confirmed. Creating a new Maestro session."
                        if auth
                        else "Confirmed new session binding. Nothing executed yet."
                    ),
                    phase=self._txn.phase,
                    txn=self._txn,
                    binding=binding,
                    candidates=[],
                    execute_authorized=bool(auth),
                    release_mq=True,
                )

            if txn is None and pending is None:
                return ConfirmationHandleResult(
                    action="rejected",
                    message="No pending Maestro confirmation to accept.",
                    spoken_summary="No pending confirmation.",
                    phase=ConfirmationPhase.IDLE.value,
                    release_mq=True,
                )

            cands = list(txn.candidates) if txn else list(pending.candidates)
            idx = txn.selected_index if txn and txn.selected_index is not None else None
            if ordinal is not None:
                idx = int(ordinal) - 1
            if idx is None:
                idx = 0
            if idx < 0 or idx >= len(cands):
                return ConfirmationHandleResult(
                    action="need_confirm",
                    message="Select a valid candidate before confirming.",
                    spoken_summary=short_confirmation_speech(txn, n=len(cands)),
                    phase=(txn.phase if txn else ConfirmationPhase.CANDIDATES_PENDING.value),
                    txn=txn,
                    candidates=(txn.structured_candidates() if txn else []),
                    release_mq=True,
                )
            cand = cands[idx]
            ref = candidate_ref(cand)
            if not ref or not ref.startswith("vs_"):
                return ConfirmationHandleResult(
                    action="rejected",
                    message=(
                        "Selected option has no verified Maestro session_ref. "
                        "Fail closed; nothing was executed."
                    ),
                    spoken_summary="Invalid session reference. Nothing was executed.",
                    phase=ConfirmationPhase.IDLE.value,
                    release_mq=True,
                )
            # Marker must never equal the opaque ref path.
            marker = (txn.marker if txn else "") or ""
            if marker and ref.casefold() == marker.casefold():
                return ConfirmationHandleResult(
                    action="rejected",
                    message="Operator marker cannot be used as session_ref.",
                    spoken_summary="Invalid session reference. Nothing was executed.",
                    phase=ConfirmationPhase.IDLE.value,
                    release_mq=True,
                )
            binding = self._store.confirm(
                session_ref=ref,
                project_id=str(cand.get("project_id") or cand.get("project") or ""),
                label=str(cand.get("label") or cand.get("title") or ""),
                thread_title=str(
                    cand.get("thread_title")
                    or cand.get("thread_name")
                    or cand.get("title")
                    or ""
                ),
                mode="resume",
                client_request_id=client_request_id,
            )
            auth = None
            if execute_allowed:
                auth = ExecuteAuthorization(
                    ticket_id=uuid.uuid4().hex,
                    mode="resume",
                    session_ref=ref,
                    mq_request_id=mq_request_id,
                    operator_text=(
                        (txn.original_user_text if txn else "")
                        or (pending.original_user_text if pending else "")
                    ),
                    forward_prompt=(
                        (txn.prompt if txn else "")
                        or (pending.prompt if pending else "")
                    ),
                    created_at=time.time(),
                )
            new_txn = ConfirmationTransaction(
                txn_id=(txn.txn_id if txn else uuid.uuid4().hex),
                phase=(
                    ConfirmationPhase.EXECUTE_AUTHORIZED.value
                    if auth
                    else ConfirmationPhase.BOUND.value
                ),
                candidates=[],
                selected_index=idx,
                prompt=(txn.prompt if txn else (pending.prompt if pending else "")),
                original_user_text=(
                    txn.original_user_text
                    if txn
                    else (pending.original_user_text if pending else "")
                ),
                propose_create=False,
                marker=marker,
                created_at=time.time(),
                execute_auth=auth,
            )
            self._txn = new_txn
            return ConfirmationHandleResult(
                action="execute_resume" if auth else "bound",
                message=(
                    "Resuming confirmed Maestro session."
                    if auth
                    else f"Bound Maestro session `{ref}`. Enable Execute to run work."
                ),
                spoken_summary=(
                    "Confirmed. Resuming the Maestro session."
                    if auth
                    else "Session bound. Nothing was executed yet."
                ),
                phase=new_txn.phase,
                txn=new_txn,
                binding=binding,
                candidates=[],
                execute_authorized=bool(auth),
                release_mq=True,
            )

    def consume_execute_auth(self) -> ExecuteAuthorization | None:
        with self._lock:
            txn = self._txn
            if txn is None or txn.execute_auth is None:
                return None
            auth = txn.execute_auth
            if auth.consumed:
                return None
            auth.consumed = True
            txn.execute_auth = auth
            txn.phase = ConfirmationPhase.BOUND.value
            self._txn = txn
            return auth

    def try_handle_utterance(
        self,
        text: str,
        *,
        execute_allowed: bool = False,
        mq_request_id: str = "",
        client_request_id: str = "",
    ) -> ConfirmationHandleResult | None:
        """Handle yes/no/create/ordinal in Python. Return None for ordinary chat."""
        with self._lock:
            txn = self._txn
            pending = self._store.get_pending()
            if txn is None and pending is None:
                return None
            decision, ordinal = parse_user_confirmation(text)
            if decision == "none":
                # Ordinary conversation remains independent of the pending txn.
                return None
            if decision == "no":
                return self.reject()
            if decision == "create":
                return self.confirm(
                    create=True,
                    execute_allowed=execute_allowed,
                    mq_request_id=mq_request_id,
                    client_request_id=client_request_id,
                )
            # yes / ordinal
            if ordinal is not None and (
                txn is None
                or txn.selected_index is None
                or txn.phase == ConfirmationPhase.CANDIDATES_PENDING.value
            ):
                # Selecting then confirming in one utterance when ordinal given,
                # or bare yes → confirm default/selected.
                pass
            return self.confirm(
                ordinal=ordinal,
                create=False,
                execute_allowed=execute_allowed,
                mq_request_id=mq_request_id,
                client_request_id=client_request_id,
            )


_MACHINE: VemaConfirmationMachine | None = None
_MACHINE_LOCK = threading.Lock()


def get_confirmation_machine(
    store: SessionBindingStore | None = None,
) -> VemaConfirmationMachine:
    global _MACHINE
    with _MACHINE_LOCK:
        if _MACHINE is None:
            _MACHINE = VemaConfirmationMachine(store=store)
        return _MACHINE


def reset_confirmation_machine_for_tests(
    store: SessionBindingStore | None = None,
) -> VemaConfirmationMachine:
    global _MACHINE
    with _MACHINE_LOCK:
        _MACHINE = VemaConfirmationMachine(store=store)
        return _MACHINE
