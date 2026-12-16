"""RAM-only Pydantic AI conversation lifecycle (one session per process)."""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from listen.logging_util import log_event

Summarizer = Callable[[str], str]


def _estimate_tokens(
    messages: list[Any], extra: str = "", *, chars_per_token: int = 4
) -> int:
    raw = extra
    try:
        raw += json.dumps(
            [str(m) for m in messages],
            ensure_ascii=False,
            default=str,
        )
    except Exception:
        raw += str(messages)
    return max(1, len(raw) // max(2, int(chars_per_token)))


def audit_token_estimate(
    messages: list[Any], extra: str = "", *, chars_per_token: int = 4
) -> dict[str, Any]:
    """Diagnostic only: compare str(message) inflation vs plain text parts.

    Does not change compaction policy. Used by UAT / offline audits.
    """
    str_blob = ""
    plain_blob = ""
    for m in messages:
        s = str(m)
        str_blob += s
        # Prefer pydantic-ai part content when present.
        parts = getattr(m, "parts", None) or []
        if parts:
            for part in parts:
                c = getattr(part, "content", None)
                if isinstance(c, str):
                    plain_blob += c
                else:
                    plain_blob += str(part)
        else:
            plain_blob += s
    str_blob += extra or ""
    plain_blob += extra or ""
    cpt = max(2, int(chars_per_token))
    return {
        "messages": len(messages),
        "chars_per_token": cpt,
        "str_chars": len(str_blob),
        "plain_chars": len(plain_blob),
        "str_est_tokens": max(1, len(str_blob) // cpt),
        "plain_est_tokens": max(1, len(plain_blob) // cpt),
        "inflation_ratio": (
            round(len(str_blob) / max(1, len(plain_blob)), 3) if plain_blob else None
        ),
        "method": "json.dumps([str(m)…]) — includes Pydantic repr/metadata",
    }


def _toolish(msg: Any) -> bool:
    parts = getattr(msg, "parts", None) or []
    for part in parts:
        name = type(part).__name__.casefold()
        if "tool" in name:
            return True
    kind = str(getattr(msg, "kind", "") or type(msg).__name__).casefold()
    return "tool" in kind


def _cut_preserving_tool_pairs(messages: list[Any], drop_count: int) -> list[Any]:
    """Drop oldest messages; do not split a tool-call from its result."""
    if drop_count <= 0 or drop_count >= len(messages):
        return list(messages)
    cut = drop_count
    while cut < len(messages) and _toolish(messages[cut]):
        cut += 1
    # If the first kept message is a tool result, include the previous tool call.
    if cut < len(messages) and _toolish(messages[cut]) is False:
        pass
    if cut > 0 and cut < len(messages) and _toolish(messages[cut]):
        while cut > 0 and _toolish(messages[cut - 1]):
            cut -= 1
    return list(messages[cut:])


@dataclass
class ConversationSession:
    """One active VEGA conversation (process lifetime, RAM only)."""

    conversation: Any | None = None
    conversation_id: str = ""
    epoch: int = 0
    turn_count: int = 0
    summary: str = ""
    last_compact_fingerprint: str = ""
    inflight_epoch: int | None = None
    backend: str = "pydantic_ai"


@dataclass
class SessionConfig:
    num_ctx: int = 32768
    compact_high: float = 0.72
    compact_low: float = 0.45
    keep_recent_turns: int = 8
    chars_per_token: int = 4


_lock = threading.RLock()
_session = ConversationSession()


def reset_session_for_tests() -> None:
    """Drop process session. Tests only."""
    global _session
    with _lock:
        _session = ConversationSession()


def session_config_from_mapping(raw: dict[str, Any] | None) -> SessionConfig:
    data = dict(raw or {})
    section = data.get("pydantic_ai") if isinstance(data.get("pydantic_ai"), dict) else data
    def _num(name: str, default: float) -> float:
        try:
            return float(section.get(name, default))
        except (TypeError, ValueError):
            return default

    return SessionConfig(
        num_ctx=max(2048, int(_num("num_ctx", 32768))),
        compact_high=min(0.95, max(0.4, _num("compact_high", 0.72))),
        compact_low=min(0.8, max(0.2, _num("compact_low", 0.45))),
        keep_recent_turns=max(2, int(_num("keep_recent_turns", 8))),
        chars_per_token=max(2, int(_num("chars_per_token", 4))),
    )


def get_session() -> ConversationSession:
    with _lock:
        return _session


def _blank_conversation() -> Any:
    try:
        from pydantic_ai import Conversation

        return Conversation()
    except Exception:
        cid = uuid.uuid4().hex
        bag = type("ConversationBag", (), {})()
        bag.messages = []
        bag.conversation_id = cid
        return bag


def ensure_conversation() -> ConversationSession:
    with _lock:
        if _session.conversation is None:
            conv = _blank_conversation()
            _session.conversation = conv
            _session.conversation_id = str(
                getattr(conv, "conversation_id", "") or uuid.uuid4().hex
            )
            _session.turn_count = 0
            _session.summary = ""
            log_event(
                "conversation",
                "conversation.created",
                conversation_id=_session.conversation_id,
                backend=_session.backend,
                epoch=_session.epoch,
            )
        return _session


def new_conversation(*, reason: str = "operator") -> str:
    """Discard local conversation. Does not cancel Maestro remote work."""
    with _lock:
        old = _session.conversation_id
        _session.epoch += 1
        _session.conversation = _blank_conversation()
        _session.conversation_id = str(
            getattr(_session.conversation, "conversation_id", "") or uuid.uuid4().hex
        )
        _session.turn_count = 0
        _session.summary = ""
        _session.last_compact_fingerprint = ""
        _session.inflight_epoch = None
        log_event(
            "conversation",
            "conversation.cleared",
            conversation_id=_session.conversation_id,
            previous_conversation_id=old,
            backend=_session.backend,
            epoch=_session.epoch,
            reason=reason,
        )
        log_event(
            "conversation",
            "conversation.created",
            conversation_id=_session.conversation_id,
            backend=_session.backend,
            epoch=_session.epoch,
        )
        return _session.conversation_id


def begin_turn() -> int:
    with _lock:
        sess = ensure_conversation()
        # Bump per user turn so stale TTS/LLM callbacks cannot resume cancelled speech.
        sess.epoch += 1
        sess.inflight_epoch = sess.epoch
        sess.turn_count += 1
        log_event(
            "conversation",
            "conversation.turn.started",
            conversation_id=sess.conversation_id,
            backend=sess.backend,
            turn_count=sess.turn_count,
            epoch=sess.epoch,
        )
        return sess.epoch


def finish_turn(*, epoch: int, ok: bool) -> bool:
    """Return False if this turn is stale (new_conversation happened)."""
    with _lock:
        if _session.epoch != epoch:
            log_event(
                "conversation",
                "conversation.stale_result.discarded",
                conversation_id=_session.conversation_id,
                backend=_session.backend,
                epoch=_session.epoch,
                discarded_epoch=epoch,
            )
            return False
        _session.inflight_epoch = None
        log_event(
            "conversation",
            "conversation.turn.completed",
            conversation_id=_session.conversation_id,
            backend=_session.backend,
            turn_count=_session.turn_count,
            ok=ok,
        )
        return True


def commit_conversation(conv: Any, conversation_id: str, *, epoch: int) -> None:
    with _lock:
        if _session.epoch != epoch:
            return
        _session.conversation = conv
        if conversation_id:
            _session.conversation_id = conversation_id


def messages_of(conv: Any) -> list[Any]:
    return list(getattr(conv, "messages", []) or [])


def _plain_text(msg: Any) -> str:
    if _toolish(msg):
        return ""
    chunks: list[str] = []
    for part in getattr(msg, "parts", None) or []:
        if isinstance(part, str):
            chunks.append(part)
            continue
        content = getattr(part, "content", None)
        if isinstance(content, str):
            chunks.append(content)
    extra = getattr(msg, "text", None)
    if isinstance(extra, str):
        chunks.append(extra)
    return " ".join(chunks).strip()


def _is_user_turn(msg: Any) -> bool:
    if _toolish(msg):
        return False
    blob = f"{type(msg).__name__} {getattr(msg, 'kind', '')}".casefold()
    if "response" in blob:
        return False
    return True


def _is_host_injected_user_blob(text: str) -> bool:
    """True for request-only ambient/Mac blobs that must not become user facts."""
    t = (text or "").lstrip()
    if t.startswith("=== AMBIENT_CONTEXT"):
        return True
    if t.startswith("[HOST_MAC_TELEMETRY"):
        return True
    if "=== AMBIENT_CONTEXT" in t[:200] and "=== CURRENT_REQUEST ===" in t:
        return True
    return False


def dropped_user_facts(dropped: list[Any], *, limit: int = 8) -> str:
    """Verbatim user lines from dropped turns. Not a source of request ids."""
    lines: list[str] = []
    for msg in dropped:
        if not _is_user_turn(msg):
            continue
        text = _plain_text(msg)
        if not text or text.startswith("Older turns compressed"):
            continue
        if _is_host_injected_user_blob(text):
            continue
        if len(text) > 220:
            text = text[:220].rstrip() + "..."
        if text not in lines:
            lines.append(text)
    tail = lines[-limit:]
    if not tail:
        return ""
    return "User statements kept from older turns:\n" + "\n".join(
        f"- {line}" for line in tail
    )


def _protected_tool_runs(messages: list[Any], protect_ids: list[str]) -> list[Any]:
    """Keep tool-call/result runs that mention a verified request id."""
    ids = [i for i in protect_ids if i]
    if not ids:
        return []
    out: list[Any] = []
    i = 0
    while i < len(messages):
        if _toolish(messages[i]):
            j = i + 1
            while j < len(messages) and _toolish(messages[j]):
                j += 1
            run = messages[i:j]
            blob = "".join(str(m) for m in run)
            if any(pid in blob for pid in ids):
                out.extend(run)
            i = j
            continue
        i += 1
    return out


def maybe_compact(
    conv: Any,
    *,
    cfg: SessionConfig,
    summarizer: Summarizer | None = None,
    protect_ids: list[str] | None = None,
) -> Any:
    """Reduce history toward compact_low if over compact_high. Never raises."""
    msgs = messages_of(conv)
    if not msgs:
        return conv
    extra = get_session().summary
    used = _estimate_tokens(msgs, extra, chars_per_token=cfg.chars_per_token)
    budget = cfg.num_ctx
    high = int(budget * cfg.compact_high)
    low = int(budget * cfg.compact_low)
    if used < high:
        return conv
    fp = f"{len(msgs)}:{used}"
    if fp == get_session().last_compact_fingerprint:
        return conv

    started = time.perf_counter()
    log_event(
        "conversation",
        "conversation.compaction.started",
        conversation_id=get_session().conversation_id,
        messages_before=len(msgs),
        estimated_tokens=used,
        num_ctx=budget,
    )
    keep = max(2, cfg.keep_recent_turns * 2)
    drop = max(0, len(msgs) - keep)
    kept = _cut_preserving_tool_pairs(msgs, drop)
    while (
        _estimate_tokens(kept, extra, chars_per_token=cfg.chars_per_token) > low
        and len(kept) > 4
    ):
        kept = _cut_preserving_tool_pairs(kept, 2)

    protected = _protected_tool_runs(msgs, list(protect_ids or []))
    if protected:
        kept_ids = {id(m) for m in kept}
        prefix = [m for m in protected if id(m) not in kept_ids]
        kept = prefix + kept

    dropped = [m for m in msgs if id(m) not in {id(x) for x in kept}]
    facts = dropped_user_facts(dropped)
    summary = get_session().summary
    if facts and facts not in (summary or ""):
        summary = facts if not summary else f"{facts}\n{summary}"
    if dropped and summarizer is not None:
        try:
            sketch = "\n".join(str(m)[:200] for m in dropped[:40])
            # Never treat summary as source of request ids.
            model_sum = summarizer(sketch)[:400]
            if model_sum:
                summary = f"{facts}\n{model_sum}".strip() if facts else model_sum
        except Exception as exc:  # noqa: BLE001
            log_event(
                "conversation",
                "conversation.compaction.failed",
                level="WARNING",
                conversation_id=get_session().conversation_id,
                error_type=type(exc).__name__,
                elapsed_ms=round((time.perf_counter() - started) * 1000.0, 1),
            )
            if not facts:
                return conv

    summary = (summary or "")[:800]
    if summary:
        try:
            from pydantic_ai.messages import ModelRequest, UserPromptPart

            kept = [
                ModelRequest(
                    parts=[
                        UserPromptPart(
                            content=(
                                "Older turns compressed. Not a source of Maestro "
                                "request ids.\n"
                                + summary
                            )
                        )
                    ]
                )
            ] + list(kept)
        except Exception:
            pass

    cid = str(getattr(conv, "conversation_id", "") or get_session().conversation_id)
    new_conv: Any
    try:
        from pydantic_ai import Conversation

        new_conv = Conversation(messages=list(kept), conversation_id=cid)
    except Exception:
        new_conv = type("CompactedConversation", (), {})()
        new_conv.messages = list(kept)
        new_conv.conversation_id = cid

    with _lock:
        _session.conversation = new_conv
        _session.summary = summary
        _session.last_compact_fingerprint = (
            f"{len(kept)}:{_estimate_tokens(kept, summary, chars_per_token=cfg.chars_per_token)}"
        )
    log_event(
        "conversation",
        "conversation.compaction.completed",
        conversation_id=get_session().conversation_id,
        messages_before=len(msgs),
        messages_after=len(kept),
        estimated_tokens=_estimate_tokens(
            kept, summary, chars_per_token=cfg.chars_per_token
        ),
        elapsed_ms=round((time.perf_counter() - started) * 1000.0, 1),
        had_summary=bool(summary),
    )
    return new_conv


def local_ollama_summarizer(text: str, *, model: str = "qwen3.5:9b") -> str:
    """Bounded local summary. Does not call Maestro. Raises on failure."""
    import urllib.request

    body = json.dumps(
        {
            "model": model,
            "stream": False,
            "prompt": (
                "Summarize this older VEGA conversation in at most 8 short bullets. "
                "Keep user-stated facts, names, and codes verbatim. "
                "Do not invent request ids or project findings.\n\n"
                + text[:4000]
            ),
            "options": {"num_predict": 200, "temperature": 0.2},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        raw = json.loads(resp.read().decode("utf-8", errors="replace"))
    return str(raw.get("response") or "").strip()[:800]
