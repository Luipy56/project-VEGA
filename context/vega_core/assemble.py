"""Deterministic context assembly and plain-content compaction."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .memory import MemoryBundle, format_observation


CHARS_PER_TOKEN = 4


class OversizedRequestError(ValueError):
    """Current request alone exceeds usable context budget."""


@dataclass
class Budget:
    num_ctx: int = 32768
    reserve_generation_tokens: int = 2048
    compact_high_ratio: float = 0.72
    keep_recent_exchanges: int = 12  # user+assistant pairs ≈ 24 messages

    @property
    def usable_tokens(self) -> int:
        return max(1024, self.num_ctx - self.reserve_generation_tokens)

    @property
    def usable_chars(self) -> int:
        return self.usable_tokens * CHARS_PER_TOKEN


def load_system_prompt(root: Path) -> str:
    path = root / "prompts" / "system.txt"
    return path.read_text(encoding="utf-8").strip()


def load_schema(root: Path, *, response_only: bool = False) -> dict[str, Any]:
    name = "response_only.schema.json" if response_only else "response.schema.json"
    path = root / "schema" / name
    return json.loads(path.read_text(encoding="utf-8"))


def est_tokens(chars: int) -> int:
    return max(1, int(chars) // CHARS_PER_TOKEN)


def content_chars(messages: list[dict[str, Any]]) -> int:
    n = 0
    for m in messages:
        c = m.get("content")
        if isinstance(c, str):
            n += len(c)
        else:
            n += len(json.dumps(c, ensure_ascii=False))
    return n


def _is_turn_marker(content: str) -> bool:
    return content.startswith("[") and content.endswith("]")


def compact_conversation(
    messages: list[dict[str, str]],
    *,
    budget: Budget,
    system_chars: int,
    schema_chars: int,
    ambient_chars: int = 0,
    current_chars: int = 0,
    verified_chars: int = 0,
) -> tuple[list[dict[str, str]], dict[str, Any] | None]:
    """Drop oldest complete exchanges when over plain-content budget. No LLM.

    Budget includes system, schema, current request, ambient, verified result,
    and generation reserve (via usable_tokens). Turn markers (silent /
    operation-only) stay paired with their user turn when possible.
    """
    high_chars = int(budget.usable_tokens * budget.compact_high_ratio) * CHARS_PER_TOKEN
    overhead = (
        system_chars + schema_chars + ambient_chars + current_chars + verified_chars
    )
    used = content_chars(messages) + overhead
    if used <= high_chars:
        return messages, None
    before = len(messages)
    keep_msgs = max(4, budget.keep_recent_exchanges * 2)
    kept = list(messages[-keep_msgs:])
    low_chars = int(budget.usable_tokens * 0.45) * CHARS_PER_TOKEN
    while content_chars(kept) + overhead > low_chars and len(kept) > 4:
        # Drop oldest user+assistant pair; preserve markers inside kept window
        if len(kept) >= 2 and kept[0].get("role") == "user":
            kept = kept[2:]
        else:
            kept = kept[1:]
    info = {
        "messages_before": before,
        "messages_after": len(kept),
        "plain_chars_before": content_chars(messages),
        "plain_chars_after": content_chars(kept),
        "overhead_chars": overhead,
        "ambient_chars": ambient_chars,
        "current_chars": current_chars,
        "verified_chars": verified_chars,
        "method": "plain_content_drop_oldest_exchanges",
        "extra_inference": False,
        "preserved_markers": sum(
            1 for m in kept if _is_turn_marker(m.get("content") or "")
        ),
    }
    return kept, info


def check_request_fits(
    *,
    budget: Budget,
    system_chars: int,
    schema_chars: int,
    current_chars: int,
    ambient_chars: int = 0,
    verified_chars: int = 0,
) -> None:
    """Fail explicitly when the current request alone cannot fit."""
    fixed = (
        system_chars
        + schema_chars
        + current_chars
        + ambient_chars
        + verified_chars
    )
    if est_tokens(fixed) > budget.usable_tokens:
        raise OversizedRequestError(
            f"request exceeds usable context "
            f"({est_tokens(fixed)} tokens > {budget.usable_tokens} usable; "
            f"num_ctx={budget.num_ctx}, reserve={budget.reserve_generation_tokens})"
        )


def _conversation_has_timestamps(messages: list[dict[str, Any]]) -> bool:
    if not messages:
        return True
    return all(m.get("ts") is not None for m in messages)


def assemble_ollama_messages(
    memory: MemoryBundle,
    *,
    user_text: str,
    system_prompt: str,
    verified_result: str | None = None,
    include_ambient: bool = True,
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Build outgoing chat messages. Ambient is request-only, not stored.

    Direct turns keep native roles. User and ambient lines carry local time
    and a provenance label so the model can read chronology. Ambient stays
    out of conversation memory.
    """
    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    ambient_frags = memory.ambient.recent_fragments() if include_ambient else []
    ambient = "\n".join(format_observation(ts, text, "AMBIENT") for ts, text in ambient_frags)
    history = list(memory.conversation.messages)
    if ambient_frags and _conversation_has_timestamps(history):
        merged: list[tuple[float, int, str, Any]] = []
        for i, item in enumerate(history):
            merged.append((float(item.get("ts") or 0.0), i, "conv", item))
        base = len(history)
        for j, (ts, text) in enumerate(ambient_frags):
            merged.append((float(ts), base + j, "ambient", text))
        merged.sort(key=lambda row: (row[0], row[1]))
        for stamp, _seq, kind, payload in merged:
            if kind == "ambient":
                messages.append(
                    {
                        "role": "user",
                        "content": format_observation(stamp, str(payload), "AMBIENT"),
                    }
                )
            else:
                item = payload
                role = str(item.get("role") or "user")
                content = str(item.get("content") or "")
                if role == "user":
                    content = format_observation(item.get("ts"), content, "USER")
                messages.append({"role": role, "content": content})
    else:
        for item in history:
            role = str(item.get("role") or "user")
            content = str(item.get("content") or "")
            if role == "user" and item.get("ts") is not None:
                content = format_observation(item.get("ts"), content, "USER")
            messages.append({"role": role, "content": content})
        for ts, text in ambient_frags:
            messages.append(
                {"role": "user", "content": format_observation(ts, text, "AMBIENT")}
            )
    verified_chars = 0
    if verified_result:
        verified_block = (
            "=== VERIFIED_OPERATION_RESULT (trusted host data) ===\n"
            f"{verified_result}\n"
            "Format a user-facing response. Do not invent measurements. "
            "Do not request further actions."
        )
        messages.append({"role": "user", "content": verified_block})
        verified_chars = len(verified_block)
    current = (user_text or "").strip()
    current_ts = memory.conversation.now()
    messages.append(
        {
            "role": "user",
            "content": format_observation(current_ts, current, "USER"),
        }
    )
    meta = {
        "history_messages": len(memory.conversation.messages),
        "ambient_chars": len(ambient),
        "ambient_observations": len(ambient_frags),
        "current_chars": len(current),
        "system_chars": len(system_prompt),
        "verified_chars": verified_chars,
        "has_verified_result": bool(verified_result),
        "outgoing_content_chars": content_chars(messages),
        "outgoing_est_tokens": est_tokens(content_chars(messages)),
        "chronology": "timestamped_provenance",
    }
    return messages, meta
