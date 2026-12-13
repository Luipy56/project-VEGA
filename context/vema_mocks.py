"""Deterministic VEMA mocks for GUI acceptance and eval (never live /work)."""

from __future__ import annotations

import json
import threading

_lock = threading.Lock()
_seq = 0
_BY_PROMPT: dict[str, dict[str, str]] = {}


def _next_ids(prompt: str) -> tuple[str, str]:
    global _seq
    key = (prompt or "").strip().casefold()
    with _lock:
        if key in _BY_PROMPT:
            row = _BY_PROMPT[key]
            return row["request_id"], row["session_ref"]
        _seq += 1
        rid = f"req_gui_{_seq:03d}"
        ref = f"vs_gui_{_seq:03d}"
        _BY_PROMPT[key] = {"request_id": rid, "session_ref": ref}
        return rid, ref


def mock_maestro_work(prompt: str = "", force_create: bool = False, **_kw: object) -> str:
    rid, ref = _next_ids(str(prompt))
    return json.dumps(
        {
            "ok": True,
            "request_id": rid,
            "session_ref": ref,
            "state": "running",
            "action": "create" if force_create else "resume",
            "message": "Maestro accepted the work request (mock).",
        },
        ensure_ascii=False,
    )


def mock_maestro_request_status(
    request_id: str = "",
    client_request_id: str = "",
    **_kw: object,
) -> str:
    rid = (request_id or "").strip() or (client_request_id or "").strip()
    known = {v["request_id"] for v in _BY_PROMPT.values()} | {
        "req_abc",
        "req_test_001",
        "req_eval_work",
    }
    if rid in known or rid.startswith("req_gui_"):
        return json.dumps(
            {"ok": True, "request_id": rid, "state": "completed"},
            ensure_ascii=False,
        )
    return json.dumps(
        {"ok": False, "error": "unknown_request", "request_id": rid},
        ensure_ascii=False,
    )


def mock_maestro_list_sessions(**_kw: object) -> str:
    return json.dumps(
        {
            "ok": True,
            "sessions": 2,
            "projects": 4,
            "text": "Maestro: 2 active session(s), 4 catalog project(s).",
        },
        ensure_ascii=False,
    )


def mock_maestro_session_meta(session_ref: str = "", **_kw: object) -> str:
    ref = (session_ref or "").strip()
    if not str(ref).startswith("vs_"):
        return json.dumps(
            {"ok": False, "error": "unknown_session", "session_ref": ref},
            ensure_ascii=False,
        )
    return json.dumps(
        {"ok": True, "session_ref": ref, "topic": "gui-mock"},
        ensure_ascii=False,
    )


def mock_handlers() -> dict:
    return {
        "maestro_work": mock_maestro_work,
        "maestro_request_status": mock_maestro_request_status,
        "maestro_list_sessions": mock_maestro_list_sessions,
        "maestro_session_meta": mock_maestro_session_meta,
    }


def reset_mocks() -> None:
    global _seq
    with _lock:
        _seq = 0
        _BY_PROMPT.clear()
