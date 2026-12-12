"""Top-level intent routes for VEGA (LLM-first after conservative Laya).

Pipeline after wake / manual submit:

1. Internal VEGA controls (Extended Voice) — handled before this module
2. Laya — supported local tools only (conservative thresholds)
3. Qwen — default for every other valid request

Laya does **not** classify conversation, follow-ups, or Maestro. Soft misses,
negation, unsupported apps, and unsafe/multi-action shapes go to ``llm`` so
tools never run on those paths; Qwen answers without tool execution.
"""

from __future__ import annotations

from dataclasses import dataclass

ROUTE_LOCAL_TOOL = "local_tool"
ROUTE_LLM = "llm"
ROUTE_UNKNOWN = "unknown"

# Deprecated aliases (FEAT 2401 names) — same string as ROUTE_LLM after 2501.
ROUTE_LLM_GENERAL = ROUTE_LLM
ROUTE_LLM_CONTEXT = ROUTE_LLM

TOP_LEVEL_ROUTES = frozenset(
    {
        ROUTE_LOCAL_TOOL,
        ROUTE_LLM,
        ROUTE_UNKNOWN,
    }
)

# Synthetic intent for Response Panel / diagnostics (not in intents.json).
GENERAL_INTENT = "llm"


@dataclass(frozen=True)
class TopLevelRoute:
    """Top-level route decision for diagnostics and wake wiring."""

    route: str
    confidence: float
    reason: str


def _clip_confidence(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def route_request(
    text: str,
    *,
    laya_accepted: bool,
    laya_intent: str | None = None,
    laya_score: float | None = None,
    laya_reason: str | None = None,
) -> TopLevelRoute:
    """Authoritative post-control route: local_tool (safe Laya) → else llm.

    Internal Extended Voice controls are handled *before* this function.
    Empty input is the only ``unknown`` (no empty LLM/Laya call). Soft Laya
    misses, negation, unsupported apps, and unsafe shapes all return ``llm``
    so tools never execute on those paths.
    """
    cleaned = (text or "").strip()
    if laya_accepted and laya_intent:
        score = 0.9 if laya_score is None else float(laya_score)
        return TopLevelRoute(
            route=ROUTE_LOCAL_TOOL,
            confidence=_clip_confidence(score),
            reason=f"laya accepted {laya_intent}",
        )

    if not cleaned:
        return TopLevelRoute(
            route=ROUTE_UNKNOWN,
            confidence=0.99,
            reason="empty input",
        )

    reason = (laya_reason or "no clear tool").strip() or "no clear tool"
    return TopLevelRoute(
        route=ROUTE_LLM,
        confidence=0.55 if laya_score is None else _clip_confidence(float(laya_score)),
        reason=f"laya miss → llm ({reason})",
    )


def classify_top_level_route(
    text: str,
    *,
    laya_accepted: bool,
    laya_intent: str | None = None,
    laya_score: float | None = None,
    laya_reason: str | None = None,
) -> TopLevelRoute:
    """Backward-compatible alias for :func:`route_request`."""
    return route_request(
        text,
        laya_accepted=laya_accepted,
        laya_intent=laya_intent,
        laya_score=laya_score,
        laya_reason=laya_reason,
    )
