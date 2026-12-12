"""Non-LLM temporal context retrieval (Phase 2A FEAT 0003 / orch 2502).

Pure functions over fragment snapshots. No embeddings, no LLM calls,
no disk I/O. Callers pass ``buffer.list()`` (or any sequence).
"""

from __future__ import annotations

from collections.abc import Sequence

from context.buffer import TemporalFragment

# Hybrid initial pack defaults (FEAT 2502 / docs/phase2_llm_orchestration.md).
DEFAULT_MIN_FRAGMENTS = 5
DEFAULT_TARGET_CONTEXT_CHARS = 3200
DEFAULT_MAX_INITIAL_CONTEXT_CHARS = 5600
DEFAULT_ESTIMATED_CHARS_PER_TOKEN = 4


def retrieve_near(
    fragments: Sequence[TemporalFragment],
    start_ts: float,
    end_ts: float,
) -> list[TemporalFragment]:
    """Return fragments whose timestamps fall in ``[start_ts, end_ts]``.

    Inclusive on both ends. Empty input → empty list. If ``start_ts`` >
    ``end_ts``, the bounds are swapped.
    """
    if not fragments:
        return []
    lo, hi = (start_ts, end_ts) if start_ts <= end_ts else (end_ts, start_ts)
    return [f for f in fragments if lo <= f.ts <= hi]


def retrieve_last_segments(
    fragments: Sequence[TemporalFragment],
    k: int,
) -> list[TemporalFragment]:
    """Return fragments belonging to the last ``k`` distinct segment_ids.

    Segment order follows first appearance (oldest → newest). Chronological
    order of fragments is preserved. ``k <= 0`` or empty → empty list.
    """
    if not fragments or k <= 0:
        return []
    ordered_ids: list[int] = []
    seen: set[int] = set()
    for frag in fragments:
        if frag.segment_id not in seen:
            seen.add(frag.segment_id)
            ordered_ids.append(frag.segment_id)
    keep = set(ordered_ids[-k:])
    return [f for f in fragments if f.segment_id in keep]


def retrieve_recent_cluster(
    fragments: Sequence[TemporalFragment],
    *,
    hard_gap_seconds: float,
    max_segments: int | None = None,
    max_chars: int | None = None,
) -> list[TemporalFragment]:
    """Walk backward from the newest fragment until a hard silence gap.

    Stops before including a fragment whose gap to the next-newer selected
    fragment is ``>= hard_gap_seconds``. Optional ``max_segments`` /
    ``max_chars`` also stop the walk (drop older). Chronological order.
    """
    if not fragments:
        return []

    selected_rev: list[TemporalFragment] = []
    segment_ids: set[int] = set()
    chars = 0
    newer_ts: float | None = None

    for frag in reversed(fragments):
        if newer_ts is not None and (newer_ts - frag.ts) >= hard_gap_seconds:
            break
        if (
            max_segments is not None
            and frag.segment_id not in segment_ids
            and len(segment_ids) >= max_segments
        ):
            break
        if (
            max_chars is not None
            and selected_rev
            and chars + len(frag.text) > max_chars
        ):
            break

        selected_rev.append(frag)
        segment_ids.add(frag.segment_id)
        chars += len(frag.text)
        newer_ts = frag.ts

    selected_rev.reverse()
    return selected_rev


def _fragment_char_total(fragments: Sequence[TemporalFragment]) -> int:
    """Sum of ``len(text)`` — no separator, no tokenizer."""
    return sum(len(f.text) for f in fragments)


def retrieve_hybrid_initial(
    fragments: Sequence[TemporalFragment],
    *,
    hard_gap_seconds: float,
    min_fragments: int = DEFAULT_MIN_FRAGMENTS,
    target_chars: int = DEFAULT_TARGET_CONTEXT_CHARS,
    max_chars: int = DEFAULT_MAX_INITIAL_CONTEXT_CHARS,
) -> list[TemporalFragment]:
    """Build the initial LLM context pack within a hard-gap cluster.

    Walks newest → older (same hard-gap rule as ``retrieve_recent_cluster``).
    Keeps expanding while either:

    - fewer than ``min_fragments`` are selected, or
    - total ``len(text)`` is below ``target_chars``,

    stopping before a fragment that would push the sum over ``max_chars``.
    Does **not** pad. If the contiguous cluster is smaller than the target
    (e.g. only 1800 chars available), returns the whole cluster. Char
    accounting uses ``sum(len(text))`` only — no tokenizer required.

    Empty input or non-positive ``max_chars`` → empty list. A lone first
    fragment that itself exceeds ``max_chars`` is still included (caller may
    ``format_for_prompt``); subsequent adds never push past the cap.
    """
    if not fragments or max_chars <= 0:
        return []

    min_n = max(0, int(min_fragments))
    target = max(0, int(target_chars))
    cap = int(max_chars)

    selected_rev: list[TemporalFragment] = []
    chars = 0
    newer_ts: float | None = None

    for frag in reversed(fragments):
        if newer_ts is not None and (newer_ts - frag.ts) >= hard_gap_seconds:
            break

        need_more = (
            not selected_rev
            or len(selected_rev) < min_n
            or chars < target
        )
        if not need_more:
            break

        add_len = len(frag.text)
        if selected_rev and chars + add_len > cap:
            break

        selected_rev.append(frag)
        chars += add_len
        newer_ts = frag.ts

    selected_rev.reverse()
    return selected_rev


def retrieve_expand(
    fragments: Sequence[TemporalFragment],
    current: Sequence[TemporalFragment],
    *,
    hard_gap_seconds: float,
    max_chars: int,
) -> list[TemporalFragment]:
    """Grow an existing pack older within the hard-gap cluster.

    Re-walks newest → older (same rule as ``retrieve_recent_cluster``) up to
    ``max_chars``. Typically used after hybrid initial stopped near
    ``target_chars`` so a second pass can fill toward the hard max.
    Does not pad. If the expanded walk is not larger than ``current``,
    returns ``current`` unchanged (chronological).
    """
    if not fragments or max_chars <= 0:
        return list(current)

    expanded = retrieve_recent_cluster(
        fragments,
        hard_gap_seconds=hard_gap_seconds,
        max_chars=max_chars,
    )
    if not expanded:
        return list(current)

    current_chars = _fragment_char_total(current)
    expanded_chars = _fragment_char_total(expanded)
    if expanded_chars > current_chars or len(expanded) > len(current):
        return expanded
    return list(current)


def format_for_prompt(
    fragments: Sequence[TemporalFragment],
    *,
    max_chars: int,
    separator: str = "\n",
) -> str:
    """Join fragment texts for a prompt; never emit more than ``max_chars``.

    Drops oldest fragments first. If a single remaining fragment still
    exceeds the budget, hard-truncates that text. Empty / non-positive
    ``max_chars`` → empty string.
    """
    if not fragments or max_chars <= 0:
        return ""

    selected = list(fragments)
    while len(selected) > 1:
        body = separator.join(f.text for f in selected)
        if len(body) <= max_chars:
            return body
        selected.pop(0)

    text = selected[0].text
    if len(text) <= max_chars:
        return text
    return text[:max_chars]
