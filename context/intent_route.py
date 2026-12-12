"""Lightweight top-level intent routes for VEGA (FEAT 2501; amends 2401).

Laya keeps the detailed macOS tool catalogue and its acceptance thresholds.
After a tool-first miss, this module maps the utterance into one of:

- ``local_tool`` — only when Laya already accepted a tool intent
- ``llm`` — delegate to VEGA orchestration / Qwen (no tools)
- ``unknown`` — negation, unsupported, ambiguous, unsafe only (soft Laya misses default to ``llm``)

Laya does **not** subclass general vs context vs chat; context retrieval is
orchestration's job (FEAT 2502+). Maestro/VEMA stays outside these three
(checked separately on the wake path). Heuristics never lower Ollaya
confidence thresholds.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from context.router import is_context_query, is_vema_query, normalize_query
from guards import lexical_reject_reason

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

# Strong unknown signals even when Laya already rejected.
_NEGATION_RE = re.compile(
    r"\b(don't|do not|does not|nunca|no\s+quiero)\b|"
    r"\bno\s+(abras|abro|abrir|lances|lanches|abre|hagas|ejecutes)\b|"
    r"\b(cancel|cancela|olvidalo|ignore that|never mind)\b|"
    r"\bnever\b",
    re.IGNORECASE,
)
_UNSUPPORTED_APP_RE = re.compile(
    r"\b(safari|firefox|slack|docker|notion|spotify|vscode|"
    r"visual studio code|teams|arc browser)\b",
    re.IGNORECASE,
)
_TOOLISH_VERB_RE = re.compile(
    r"\b(open|launch|start|focus|bring|show|abre|abro|abrir|lanza|lances|"
    r"pon|mute|silencia|volume|volumen)\b",
    re.IGNORECASE,
)
_SHELL_OR_PERCENT_RE = re.compile(
    r"\b(shell command|run this command|ejecuta (este )?comando)\b|"
    r"\b\d{1,3}\s*(?:%|percent\b|por\s*ciento\b)",
    re.IGNORECASE,
)
_MULTI_ACTION_RE = re.compile(
    r"\b(and|y|then)\b.+\b(volume|volumen|chrome|terminal|finder|mute|silenc)",
    re.IGNORECASE,
)

# Knowledge / conversational cues (post-reject only). Keep tool verbs out.
# Includes light ASR slips (explane / wat is / quien fue).
_GENERAL_RE = re.compile(
    r"("
    r"\bexplain(?:s|ed)?\b|\bexplane\b|\bexplanation\b|"
    r"\bwhat\s+is\b|\bwhat's\b|\bwhats\b|\bwat\s+is\b|"
    r"\bwho\s+is\b|\bwho's\b|\bwho\s+was\b|\bwho\s+are\s+you\b|"
    r"\bwhy\s+is\b|\bwhy\s+are\b|\bwhy\s+do\b|\bhow\s+does\b|"
    r"\bhow\s+do\s+(?:they|these|those|a|an|transformers?|llms?|models?)\b|"
    r"\bdefine\b|\bdefinition\b|\btell\s+me\s+about\b|\bdifference\s+between\b|"
    r"\bsummarize\b|\bsummary\b|\bcompare\b|\bmeaning\s+of\b|\bexample\s+of\b|"
    r"\bqu[eé]\s+es\b|\bqu[eé]\s+hora\b|\bqu[eé]\s+tiempo\b|"
    r"\bque\s+significa\b|\bexpl[ií]ca(?:me)?\b|"
    r"\bpor\s+qu[eé]\b|\bdefinir\b|\bdefinici[oó]n\b|\bdiferencia\s+entre\b|"
    r"\bcu[eé]ntame(?:\s+sobre|\s+un)?\b|\bhabla(?:me)?\s+de\b|\bresumen\s+de\b|"
    r"\bc[oó]mo\s+funciona\b|\bcomo\s+funciona\b|"
    r"\bqui[eé]n\s+(?:eres|es|fue)\b|\bquien\s+(?:eres|es|fue)\b|"
    r"\bayuda\b|\bchiste\b"
    r")",
    re.IGNORECASE,
)

# Imperative reply / read-back tests (manual LLM probes).
_REPLY_TEST_RE = re.compile(
    r"\b(si lees esto|if you (can )?read this|repeat after me|"
    r"di\s+\d+|say\s+\d+|dime\s+\d+)\b",
    re.IGNORECASE,
)

# Conversational small-talk that is safe for Qwen (no tool side effects).
_CHAT_RE = re.compile(
    r"\b("
    r"hello|hi\b|hey\b|good\s+(morning|afternoon|evening)|"
    r"thanks|thank\s+you|hola|buenas|gracias|"
    r"how\s+are\s+you|c[oó]mo\s+est[aá]s|que\s+tal|"
    r"qui[eé]n\s+eres|who\s+are\s+you"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TopLevelRoute:
    """Top-level route decision for diagnostics and wake wiring."""

    route: str
    confidence: float
    reason: str


def _clip_confidence(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def classify_top_level_route(
    text: str,
    *,
    laya_accepted: bool,
    laya_intent: str | None = None,
    laya_score: float | None = None,
    laya_reason: str | None = None,
) -> TopLevelRoute:
    """Map a wake utterance + Laya outcome to a top-level route.

    When ``laya_accepted`` is True, always returns ``local_tool`` (thresholds
    unchanged). Post-reject classification is lexical/heuristic only and never
    splits LLM into general vs context subclasses.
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

    norm = normalize_query(cleaned)

    if _NEGATION_RE.search(cleaned) or _NEGATION_RE.search(norm):
        return TopLevelRoute(
            route=ROUTE_UNKNOWN,
            confidence=0.95,
            reason="negation / cancel",
        )

    # Ambiguous multi-intent: tool verb + (knowledge or context) → unknown (safe).
    toolish = bool(_TOOLISH_VERB_RE.search(cleaned))
    if toolish and (_GENERAL_RE.search(cleaned) or is_context_query(cleaned)):
        return TopLevelRoute(
            route=ROUTE_UNKNOWN,
            confidence=0.8,
            reason="ambiguous tool + other multi-intent",
        )

    # Temporal / reminder phrasing → llm (orchestration owns retrieve later).
    if is_context_query(cleaned):
        return TopLevelRoute(
            route=ROUTE_LLM,
            confidence=0.92,
            reason="context / reminder phrasing → llm",
        )

    # VEMA is handled separately on the wake path; among the three it is unknown.
    if is_vema_query(cleaned):
        return TopLevelRoute(
            route=ROUTE_UNKNOWN,
            confidence=0.85,
            reason="vema/maestro delegation (separate path)",
        )

    # Tool-shaped unsupported apps: never open via LLM path.
    # Knowledge questions *about* those apps may still be llm.
    if _UNSUPPORTED_APP_RE.search(cleaned) and _TOOLISH_VERB_RE.search(cleaned):
        return TopLevelRoute(
            route=ROUTE_UNKNOWN,
            confidence=0.9,
            reason="unsupported application",
        )

    if _SHELL_OR_PERCENT_RE.search(cleaned) or _MULTI_ACTION_RE.search(cleaned):
        return TopLevelRoute(
            route=ROUTE_UNKNOWN,
            confidence=0.9,
            reason="unsafe or multi-action request",
        )

    # Reuse category lexical guards that already fired for Laya, but allow
    # knowledge "cómo funciona…" / explain phrasing through to llm.
    lexical = lexical_reject_reason(cleaned)
    if lexical and "negation" in lexical.casefold():
        return TopLevelRoute(
            route=ROUTE_UNKNOWN,
            confidence=0.95,
            reason=lexical,
        )
    if lexical and (
        "shell" in lexical.casefold()
        or "percentage" in lexical.casefold()
        or "multi-action" in lexical.casefold()
        or "instructional" in lexical.casefold()
    ):
        return TopLevelRoute(
            route=ROUTE_UNKNOWN,
            confidence=0.9,
            reason=lexical,
        )
    if lexical and "unsupported" in lexical.casefold() and toolish:
        return TopLevelRoute(
            route=ROUTE_UNKNOWN,
            confidence=0.9,
            reason=lexical,
        )

    if _GENERAL_RE.search(cleaned) or _GENERAL_RE.search(norm):
        return TopLevelRoute(
            route=ROUTE_LLM,
            confidence=0.8,
            reason="general knowledge / explanation cues",
        )

    if _REPLY_TEST_RE.search(cleaned) or _REPLY_TEST_RE.search(norm):
        return TopLevelRoute(
            route=ROUTE_LLM,
            confidence=0.78,
            reason="reply / read-back probe",
        )

    if _CHAT_RE.search(cleaned):
        return TopLevelRoute(
            route=ROUTE_LLM,
            confidence=0.7,
            reason="conversational small-talk",
        )

    # Laya how-to / tutorial rejects that look like knowledge questions.
    if lexical and "how-to" in lexical.casefold():
        if _GENERAL_RE.search(cleaned) or "?" in cleaned:
            return TopLevelRoute(
                route=ROUTE_LLM,
                confidence=0.72,
                reason="knowledge question after how-to lexical reject",
            )
        return TopLevelRoute(
            route=ROUTE_UNKNOWN,
            confidence=0.75,
            reason=lexical,
        )

    # Soft miss after Laya: prefer LLM (Qwen has no tools). Keep unknown only
    # for the strong gates above (negation, unsafe, unsupported, ambiguous).
    reason = (laya_reason or "no clear route").strip() or "no clear route"
    return TopLevelRoute(
        route=ROUTE_LLM,
        confidence=0.55,
        reason=f"laya miss → llm ({reason})",
    )
