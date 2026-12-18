"""Natural TTS segmentation for VEGA Core experimental path."""
from __future__ import annotations

import os
import re

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'\(])")
_CLAUSE = re.compile(r"(?<=[,;:])\s+")

SOFT_TARGET_CHARS = 180
HARD_SENTENCE_CHARS = 220
MIN_FRAGMENT_CHARS = 40


def segment_config_from_env() -> dict[str, int]:
    return {
        "max_chars": int(os.environ.get("VEGA_TTS_SEGMENT_MAX", str(SOFT_TARGET_CHARS)) or SOFT_TARGET_CHARS),
        "min_chars": int(os.environ.get("VEGA_TTS_SEGMENT_MIN", "60") or 60),
        "hard_chars": int(
            os.environ.get("VEGA_TTS_SEGMENT_HARD", str(HARD_SENTENCE_CHARS)) or HARD_SENTENCE_CHARS
        ),
    }


def _split_sentences(text: str) -> list[str]:
    raw = (text or "").strip()
    if not raw:
        return []
    parts = _SENTENCE_END.split(raw)
    if len(parts) == 1:
        return [raw]
    return [p.strip() for p in parts if p.strip()] or [raw]


def _choose_cut(remaining: str, soft: int, hard: int, min_frag: int) -> int:
    """Pick a natural cut near the soft target, keeping a usable residual."""
    n = len(remaining)
    window_end = min(n, hard)
    window = remaining[: window_end + 1] if window_end < n else remaining
    cut = -1
    for m in _CLAUSE.finditer(window):
        if min_frag <= m.end() <= hard:
            cut = m.end()
            if m.end() >= soft:
                break
    if cut < min_frag:
        space = remaining.rfind(" ", min_frag, min(n, hard) + 1)
        cut = space if space >= min_frag else min(soft, hard, n)
    # Avoid a very short residual: pull the cut earlier when needed.
    residual = remaining[cut:].strip()
    if residual and len(residual) < min_frag and n > hard:
        earlier_limit = max(min_frag, cut - 1)
        earlier = remaining.rfind(" ", min_frag, earlier_limit)
        if earlier >= min_frag:
            cut = earlier
        else:
            # Keep residual attached if the whole remainder still fits the hard cap.
            if n <= hard:
                return n
    return cut


def _hard_wrap(text: str, soft: int, hard: int, min_frag: int) -> list[str]:
    """Split only when genuinely over the hard sentence cap."""
    s = (text or "").strip()
    if not s:
        return []
    if len(s) <= hard:
        return [s]
    chunks: list[str] = []
    remaining = s
    while remaining:
        if len(remaining) <= hard:
            chunks.append(remaining.strip())
            break
        cut = _choose_cut(remaining, soft, hard, min_frag)
        if cut <= 0 or cut >= len(remaining):
            cut = min(hard, len(remaining))
        piece = remaining[:cut].strip()
        if piece:
            chunks.append(piece)
        remaining = remaining[cut:].strip()
    return _rebalance(chunks, hard, min_frag)


def _rebalance(parts: list[str], hard: int, min_frag: int) -> list[str]:
    """Merge tiny fragments when the joined text still fits the hard cap."""
    if not parts:
        return []
    out: list[str] = [parts[0]]
    for p in parts[1:]:
        prev = out[-1]
        joined = f"{prev} {p}".strip()
        tiny = len(p) < min_frag or len(prev) < min_frag
        if tiny and len(joined) <= hard:
            out[-1] = joined
        else:
            out.append(p)
    # Final pass: if the last fragment is still tiny, merge backward when possible.
    if len(out) >= 2 and len(out[-1]) < min_frag:
        joined = f"{out[-2]} {out[-1]}".strip()
        if len(joined) <= hard:
            out[-2] = joined
            out.pop()
    return out


def segment_speech(
    text: str,
    *,
    max_chars: int | None = None,
    min_chars: int | None = None,
    hard_chars: int | None = None,
) -> list[str]:
    """Segment validated final speech for TTS.

    - ``max_chars`` (default 180) is a soft target for grouping and cuts.
    - Complete sentences up to ``hard_chars`` (default 220) stay intact.
    - Longer text is split on sentence, then clause/space, then rebalanced
      so residual fragments are not tiny.
    - Punctuation and natural phrasing stay on the original fragments.
    """
    cfg = segment_config_from_env()
    soft = int(max_chars if max_chars is not None else cfg["max_chars"])
    min_c = int(min_chars if min_chars is not None else cfg["min_chars"])
    hard = int(hard_chars if hard_chars is not None else cfg["hard_chars"])
    soft = max(MIN_FRAGMENT_CHARS, soft)
    hard = max(soft, hard)
    min_frag = MIN_FRAGMENT_CHARS
    _ = min_c

    raw = (text or "").strip()
    if not raw:
        return []
    if len(raw) <= soft:
        return [raw]
    if len(_split_sentences(raw)) == 1 and len(raw) <= hard:
        return [raw]

    sentences = _split_sentences(raw)
    fragments: list[str] = []
    buf = ""
    for s in sentences:
        if not buf:
            buf = s
            continue
        joined = f"{buf} {s}".strip()
        if len(joined) <= soft:
            buf = joined
            continue
        fragments.extend(_hard_wrap(buf, soft, hard, min_frag))
        buf = s
    if buf:
        fragments.extend(_hard_wrap(buf, soft, hard, min_frag))
    return _rebalance([f for f in fragments if f.strip()], hard, min_frag)
