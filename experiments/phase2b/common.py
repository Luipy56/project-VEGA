"""Shared metrics for Phase 2B.0 offline comparison."""
from __future__ import annotations

import json
from typing import Any


CHARS_PER_TOKEN = 4

# Approximate static tool-schema overhead for current VEGA pydantic tool surface
# (measured offline from tool name/doc lengths; not a live provider reading).
# Source class: simulated_estimate
TOOL_SCHEMA_CHARS_ESTIMATE = 6200

# System instructions size from context/prompts/pydantic_ai.md + siblings used
# by _load_instructions — filled at runtime from repo files when available.
DEFAULT_SYSTEM_CHARS = 6258


def est_tokens(chars: int, *, cpt: int = CHARS_PER_TOKEN) -> int:
    return max(1, int(chars) // max(2, cpt))


def plain_chars(messages: list[dict[str, Any]]) -> int:
    n = 0
    for m in messages:
        c = m.get("content")
        if isinstance(c, str):
            n += len(c)
        else:
            n += len(json.dumps(c, ensure_ascii=False, default=str))
    return n


def str_repr_chars(messages: list[dict[str, Any]]) -> int:
    """Inflated estimate mimicking json.dumps([str(m)…]) metadata style."""
    return len(json.dumps([str(m) for m in messages], ensure_ascii=False, default=str))


def normalize_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for m in messages:
        out.append(
            {
                "role": m.get("role"),
                "content": m.get("content") if isinstance(m.get("content"), str) else str(m.get("content")),
                "ephemeral": bool(m.get("ephemeral")),
            }
        )
    return out


def count_system_repetitions(payloads: list[dict[str, Any]]) -> dict[str, Any]:
    """How often full system text is resent across turns."""
    total = 0
    chars = 0
    for p in payloads:
        sys_msgs = [m for m in p.get("messages", []) if m.get("role") == "system"]
        total += len(sys_msgs)
        for m in sys_msgs:
            chars += int(m.get("system_chars") or len(m.get("content") or ""))
    return {"system_message_count": total, "system_chars_resent": chars}


def ambient_stats(payloads: list[dict[str, Any]]) -> dict[str, Any]:
    hist_ambient = 0
    req_ambient = 0
    for p in payloads:
        for m in p.get("messages", []):
            c = m.get("content") or ""
            if "AMBIENT_CONTEXT" in c:
                if m.get("ephemeral"):
                    req_ambient += 1
                else:
                    hist_ambient += 1
    return {
        "ambient_blocks_in_history": hist_ambient,
        "ambient_blocks_request_only": req_ambient,
    }
