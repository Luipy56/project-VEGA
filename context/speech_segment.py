"""Sentence-aware TTS segmentation for VEGA Core experimental path."""
from __future__ import annotations

import os
import re

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'\(])")
_CLAUSE = re.compile(r"(?<=[,;:])\s+")


def segment_config_from_env() -> dict[str, int]:
    """Configurable targets (defaults match GO: ~150–200, short first)."""
    return {
        "max_chars": int(os.environ.get("VEGA_TTS_SEGMENT_MAX", "180") or 180),
        "short_first_max": int(
            os.environ.get("VEGA_TTS_SEGMENT_FIRST", "80") or 80
        ),
        "min_chars": int(os.environ.get("VEGA_TTS_SEGMENT_MIN", "40") or 40),
    }


def _split_sentences(text: str) -> list[str]:
    raw = (text or "").strip()
    if not raw:
        return []
    parts = _SENTENCE_END.split(raw)
    if len(parts) == 1:
        # No terminal punctuation: keep as one unit, then hard-wrap later.
        return [raw]
    out = [p.strip() for p in parts if p.strip()]
    return out or [raw]


def _hard_wrap(text: str, max_chars: int) -> list[str]:
    s = (text or "").strip()
    if not s:
        return []
    if len(s) <= max_chars:
        return [s]
    # Prefer clause breaks, then spaces.
    chunks: list[str] = []
    remaining = s
    while remaining:
        if len(remaining) <= max_chars:
            chunks.append(remaining.strip())
            break
        window = remaining[: max_chars + 1]
        cut = -1
        for m in _CLAUSE.finditer(window):
            cut = m.end()
        if cut < max_chars // 3:
            cut = window.rfind(" ")
        if cut < max_chars // 3:
            cut = max_chars
        piece = remaining[:cut].strip()
        if piece:
            chunks.append(piece)
        remaining = remaining[cut:].strip()
    return chunks


def segment_speech(
    text: str,
    *,
    max_chars: int | None = None,
    short_first_max: int | None = None,
    min_chars: int | None = None,
) -> list[str]:
    """Split validated final speech into speakable fragments.

    - Short first fragment (ack-like).
    - Natural punctuation boundaries.
    - Hard wrap near ``max_chars`` (default ~180).
    """
    cfg = segment_config_from_env()
    max_c = int(max_chars if max_chars is not None else cfg["max_chars"])
    first_c = int(
        short_first_max if short_first_max is not None else cfg["short_first_max"]
    )
    min_c = int(min_chars if min_chars is not None else cfg["min_chars"])
    max_c = max(40, max_c)
    first_c = max(20, min(first_c, max_c))

    sentences = _split_sentences(text)
    if not sentences:
        return []

    # Build first fragment shorter when possible.
    fragments: list[str] = []
    first = sentences[0]
    if len(first) > first_c:
        wrapped = _hard_wrap(first, first_c)
        fragments.extend(wrapped)
        rest_sentences = sentences[1:]
    else:
        fragments.append(first)
        rest_sentences = sentences[1:]

    buf = ""
    for s in rest_sentences:
        if not buf:
            buf = s
            continue
        joined = f"{buf} {s}".strip()
        if len(buf) < min_c and len(joined) <= max_c:
            buf = joined
            continue
        fragments.extend(_hard_wrap(buf, max_c))
        buf = s
    if buf:
        fragments.extend(_hard_wrap(buf, max_c))

    return [f for f in fragments if f.strip()]
