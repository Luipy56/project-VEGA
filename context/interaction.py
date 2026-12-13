"""Per-interaction correlation and single-flight VEMA work dispatch (RAM-only)."""

from __future__ import annotations

import hashlib
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class UncertainWork:
    """Last in-flight / timed-out work that may still exist on Maestro."""

    client_request_id: str
    interaction_id: str
    prompt_hash: str
    sent_at: float
    maestro_request_id: str = ""
    session_ref: str = ""


@dataclass
class InteractionState:
    interaction_id: str
    started_at: float = field(default_factory=time.time)
    work_started: bool = False
    work_finished: bool = False
    last_uncertain: bool = False
    client_request_id: str = ""
    source: str = ""  # typed | always | cli


_lock = threading.RLock()
_active: dict[str, InteractionState] = {}
_uncertain: UncertainWork | None = None
# Late HTTP responses for cancelled interactions must not start new work.
_cancelled_interactions: set[str] = set()
_MAX_CANCELLED = 64


def new_interaction_id() -> str:
    return uuid.uuid4().hex


def prompt_hash(text: str) -> str:
    raw = (text or "").strip().encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def begin_interaction(*, source: str = "") -> str:
    iid = new_interaction_id()
    with _lock:
        _active[iid] = InteractionState(interaction_id=iid, source=source or "")
        # prune old finished
        stale = [
            k
            for k, st in _active.items()
            if st.work_finished and (time.time() - st.started_at) > 600
        ]
        for k in stale:
            _active.pop(k, None)
    return iid


def mark_interaction_cancelled(interaction_id: str) -> None:
    iid = (interaction_id or "").strip()
    if not iid:
        return
    with _lock:
        _cancelled_interactions.add(iid)
        while len(_cancelled_interactions) > _MAX_CANCELLED:
            _cancelled_interactions.pop()


def is_interaction_cancelled(interaction_id: str) -> bool:
    with _lock:
        return (interaction_id or "").strip() in _cancelled_interactions


def get_uncertain() -> UncertainWork | None:
    with _lock:
        return _uncertain


def clear_uncertain(*, client_request_id: str = "") -> None:
    global _uncertain
    with _lock:
        if not client_request_id:
            _uncertain = None
            return
        if _uncertain and _uncertain.client_request_id == client_request_id:
            _uncertain = None


def claim_semantic_work(
    interaction_id: str,
    *,
    reuse_uncertain: bool = True,
) -> tuple[bool, str, str]:
    """Claim the single semantic work slot for this interaction.

    Returns ``(allowed, client_request_id, deny_reason)``.
    If a previous uncertain request exists and ``reuse_uncertain``, reuses its
    ``client_request_id`` so Maestro can idempotent-replay.
    """
    global _uncertain
    iid = (interaction_id or "").strip()
    if not iid:
        iid = begin_interaction(source="implicit")
    with _lock:
        if iid in _cancelled_interactions:
            return False, "", "interaction_cancelled"
        st = _active.get(iid)
        if st is None:
            st = InteractionState(interaction_id=iid)
            _active[iid] = st
        if st.work_started and not st.work_finished:
            return False, st.client_request_id, "work_already_in_flight"
        # Allow one retry after uncertain timeout on the same interaction,
        # reusing the idempotency key. Confirmed finishes stay locked.
        if st.work_finished and not st.last_uncertain:
            return False, st.client_request_id, "work_already_finished"
        cid = ""
        if (
            reuse_uncertain
            and _uncertain is not None
            and _uncertain.interaction_id == iid
            and _uncertain.client_request_id
        ):
            cid = _uncertain.client_request_id
        elif reuse_uncertain and st.last_uncertain and st.client_request_id:
            cid = st.client_request_id
        if not cid:
            cid = uuid.uuid4().hex
        st.work_started = True
        st.work_finished = False
        st.last_uncertain = False
        st.client_request_id = cid
        return True, cid, ""


def finish_semantic_work(
    interaction_id: str,
    *,
    client_request_id: str,
    uncertain: bool = False,
    prompt: str = "",
    maestro_request_id: str = "",
    session_ref: str = "",
) -> None:
    global _uncertain
    iid = (interaction_id or "").strip()
    with _lock:
        st = _active.get(iid)
        if st is not None:
            st.work_finished = True
            st.last_uncertain = bool(uncertain)
            if client_request_id:
                st.client_request_id = client_request_id
        if uncertain and client_request_id:
            _uncertain = UncertainWork(
                client_request_id=client_request_id,
                interaction_id=iid,
                prompt_hash=prompt_hash(prompt),
                sent_at=time.time(),
                maestro_request_id=maestro_request_id,
                session_ref=session_ref,
            )
        elif _uncertain and _uncertain.client_request_id == client_request_id:
            _uncertain = None


def reset_interaction_state_for_tests() -> None:
    global _uncertain
    with _lock:
        _active.clear()
        _cancelled_interactions.clear()
        _uncertain = None


def snapshot_for_logs(interaction_id: str) -> dict[str, Any]:
    with _lock:
        st = _active.get((interaction_id or "").strip())
        u = _uncertain
    out: dict[str, Any] = {"interaction_id": interaction_id}
    if st:
        out.update(
            {
                "work_started": st.work_started,
                "work_finished": st.work_finished,
                "client_request_id": st.client_request_id,
                "source": st.source,
            }
        )
    if u:
        out["uncertain_client_request_id"] = u.client_request_id
    return out
