"""Natural TTS segmentation for VEGA Core experimental path."""
from __future__ import annotations

import os
import re

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'\(])")
_CLAUSE = re.compile(r"(?<=[,;:])\s+")


def segment_config_from_env() -> dict[str, int]:
    return {
        "max_chars": int(os.environ.get("VEGA_TTS_SEGMENT_MAX", "180") or 180),
        "min_chars": int(os.environ.get("VEGA_TTS_SEGMENT_MIN", "60") or 60),
    }


def _split_sentences(text: str) -> list[str]:
    raw = (text or "").strip()
    if not raw:
        return []
    parts = _SENTENCE_END.split(raw)
    if len(parts) == 1:
        return [raw]
    return [p.strip() for p in parts if p.strip()] or [raw]


def _hard_wrap(text: str, max_chars: int) -> list[str]:
    """Split only when genuinely over max; prefer clause then space."""
    s = (text or "").strip()
    if not s:
        return []
    if len(s) <= max_chars:
        return [s]
    chunks: list[str] = []
    remaining = s
    while remaining:
        if len(remaining) <= max_chars:
            chunks.append(remaining.strip())
            break
        window = remaining[: max_chars + 1]
        cut = -1
        for m in _CLAUSE.finditer(window):
            if m.end() >= max_chars // 3:
                cut = m.end()
        if cut < max_chars // 3:
            cut = window.rfind(" ")
        if cut < max_chars // 3:
            cut = max_chars
        piece = remaining[:cut].strip()
        if piece:
            chunks.append(piece)
        remaining = remaining[cut:].strip()
    return _rebalance(chunks, max_chars)


def _rebalance(parts: list[str], max_chars: int) -> list[str]:
    """Merge tiny trailing fragments into the previous chunk when possible."""
    if not parts:
        return []
    out: list[str] = [parts[0]]
    for p in parts[1:]:
        prev = out[-1]
        joined = f"{prev} {p}".strip()
        # Avoid tiny tails (< 25% of max, or < 40 chars)
        if len(p) < max(40, max_chars // 4) and len(joined) <= max_chars:
            out[-1] = joined
        elif len(prev) < max(40, max_chars // 4) and len(joined) <= max_chars:
            out[-1] = joined
        else:
            out.append(p)
    return out


def segment_speech(
    text: str,
    *,
    max_chars: int | None = None,
    min_chars: int | None = None,
) -> list[str]:
    """Segment validated final speech for TTS.

    - Responses up to ``max_chars`` (default 180) stay intact.
    - Prefer complete sentences; group short adjacent sentences.
    - Prefer natural clause boundaries when a split is required.
    - No mandatory short-first fragment.
    - Rebalance residual / tiny trailing fragments.
    """
    cfg = segment_config_from_env()
    max_c = int(max_chars if max_chars is not None else cfg["max_chars"])
    min_c = int(min_chars if min_chars is not None else cfg["min_chars"])
    max_c = max(40, max_c)

    raw = (text or "").strip()
    if not raw:
        return []
    if len(raw) <= max_c:
        return [raw]

    sentences = _split_sentences(raw)
    fragments: list[str] = []
    buf = ""
    for s in sentences:
        if not buf:
            buf = s
            continue
        joined = f"{buf} {s}".strip()
        if len(joined) <= max_c and (len(buf) < min_c or len(s) < min_c):
            buf = joined
            continue
        if len(joined) <= max_c and len(buf) < max_c:
            # Keep grouping complete sentences under the cap.
            buf = joined
            continue
        fragments.extend(_hard_wrap(buf, max_c))
        buf = s
    if buf:
        fragments.extend(_hard_wrap(buf, max_c))
    return _rebalance([f for f in fragments if f.strip()], max_c)
