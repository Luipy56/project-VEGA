"""Host-side identifier checks for the Pydantic AI VEMA tools.

Rejects project-like strings used as request ids without a project-name allowlist.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

_PREFIXED = re.compile(
    r"^(?:req_|request_|cr_|client_|rid_|vs_)[A-Za-z0-9_-]{2,80}$"
)
_UUID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_HEX = re.compile(r"^[0-9a-fA-F]{8,64}$")


def _looks_like_project_name(value: str) -> bool:
    if any(ch.isspace() for ch in value) or "." in value or "/" in value:
        return True
    # Title-like tokens (Helio-3) are not request ids.
    if re.search(r"[A-Z]", value) and "-" in value and not value.startswith(
        ("req_", "request_", "cr_", "client_", "rid_", "vs_")
    ):
        return True
    return False


def request_id_error(value: str) -> str | None:
    """Return an error string when ``value`` is not a usable request id."""
    raw = (value or "").strip()
    if not raw:
        return (
            "request_id is empty. Checking a project's state uses maestro_work. "
            "maestro_request_status needs an existing request id from a prior tool result."
        )
    if _looks_like_project_name(raw):
        return (
            "rejected: this looks like a project name, not a request id. "
            "Use maestro_work to investigate the project. "
            "Do not report a running/completed state."
        )
    if _PREFIXED.match(raw) or _UUID.match(raw) or _HEX.match(raw):
        return None
    return (
        "rejected: unsupported request_id format. "
        "Pass a req_/uuid/hex id, or use maestro_work for a project investigation."
    )


def constrain_work_prompt(user_text: str, prompt: str) -> str:
    # Keep a short user task when the model expanded it into a topic essay.
    user = (user_text or "").strip()
    model = (prompt or "").strip()
    if not model:
        return model
    # Keep the user's task, including constraints, when the model writes an essay.
    if user and len(user) <= 500 and len(model) > max(len(user) + 80, int(len(user) * 1.8)):
        return user
    return model


def session_ref_error(value: str) -> str | None:
    raw = (value or "").strip()
    if not raw:
        return "session_ref is required"
    if _looks_like_project_name(raw):
        return (
            "rejected: session_ref looks like a project name. "
            "Use maestro_work, or pass a vs_/uuid session_ref from a prior tool result."
        )
    if raw.startswith("vs_") or _UUID.match(raw) or _HEX.match(raw):
        return None
    return "rejected: unsupported session_ref format"


@dataclass
class RequestLedger:
    """Verified ids observed from successful tool results (RAM only)."""

    request_ids: list[str] = field(default_factory=list)
    session_refs: list[str] = field(default_factory=list)
    client_request_ids: list[str] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)

    def remember_payload(self, text: str) -> None:
        data = _parse_loose_json(text)
        if not isinstance(data, dict):
            return
        if data.get("ok") is False:
            return
        for key, bucket in (
            ("request_id", self.request_ids),
            ("session_ref", self.session_refs),
            ("client_request_id", self.client_request_ids),
        ):
            val = str(data.get(key) or "").strip()
            if val and val not in bucket:
                bucket.append(val)

    def last_request_id(self) -> str:
        return self.request_ids[-1] if self.request_ids else ""

    def remember_user_label(self, request_id: str, label: str) -> None:
        rid = (request_id or "").strip()
        lab = " ".join((label or "").split())[:120]
        if rid and lab:
            self.labels[rid] = lab

    def match_label(self, user_text: str) -> str:
        blob = (user_text or "").casefold()
        if not blob or not self.labels:
            return ""
        stop = {
            "investigate",
            "please",
            "project",
            "status",
            "about",
            "what",
            "that",
            "this",
            "with",
            "from",
            "have",
            "finished",
            "investigation",
        }
        hits: list[str] = []
        for rid, lab in self.labels.items():
            tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9._-]{1,}", lab)
            matched = False
            for tok in tokens:
                low = tok.casefold().strip(".-_")
                if low in stop:
                    continue
                if len(low) < 4 and "." not in low and "-" not in tok:
                    continue
                if low in blob:
                    matched = True
                    break
            if matched:
                hits.append(rid)
        uniq = list(dict.fromkeys(hits))
        return uniq[0] if len(uniq) == 1 else ""


def _parse_loose_json(text: str) -> dict | None:
    raw = (text or "").strip()
    if not raw:
        return None
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def tool_error(code: str, message: str, *, hint: str = "") -> str:
    payload = {"ok": False, "error": code, "message": message}
    if hint:
        payload["hint"] = hint
    return json.dumps(payload, ensure_ascii=False)
