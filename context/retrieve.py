"""Non-LLM temporal context retrieval (Phase 2A FEAT 0003).

Pure functions over fragment snapshots. No embeddings, no LLM calls,
no disk I/O. Callers pass ``buffer.list()`` (or any sequence).
"""

from __future__ import annotations

from collections.abc import Sequence

from context.buffer import TemporalFragment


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
