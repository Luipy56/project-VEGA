"""VEGA Response panel classification (offline-testable).

Maps a CommandOutcome-like object to a compact panel payload so the Liquid
Glass UI can show Qwen / Maestro replies without a second inference call.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from context.intent_route import GENERAL_INTENT
from context.router import CONTEXT_INTENT, VEMA_INTENT

PHASE_IDLE = "idle"
PHASE_GENERATING = "generating"
PHASE_COMPLETED = "completed"
PHASE_FAILED = "failed"
PHASE_TIMEOUT = "timeout"

SOURCE_NONE = "none"
SOURCE_TOOL = "tool"
SOURCE_QWEN = "qwen"
SOURCE_MAESTRO = "maestro"

_SOURCE_LABELS = {
    SOURCE_NONE: "",
    SOURCE_TOOL: "Local tool",
    SOURCE_QWEN: "Qwen",
    SOURCE_MAESTRO: "Maestro (queued)",
}

_TIMEOUT_MARKERS = (
    "timeout",
    "timed out",
    "time out",
    "timed-out",
)


@dataclass(frozen=True)
class ResponsePanelView:
    """UI-facing snapshot for the VEGA Response section."""

    phase: str
    source: str
    text: str
    label: str
    show_answer: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "phase": self.phase,
            "source": self.source,
            "text": self.text,
            "label": self.label,
            "show_answer": self.show_answer,
        }


_REJECT_LABELS = frozenset(
    {
        "unknown",
        "unsupported_app",
        "unsupported_intent",
        "low_confidence",
        "meta_or_negation",
    }
)


def classify_source(intent: str | None, *, executed: bool = False) -> str:
    """Local tool vs generative Qwen vs Maestro stub (never imply executed)."""
    del executed  # reserved; Maestro must never look "executed" via source label
    if intent in {CONTEXT_INTENT, GENERAL_INTENT}:
        return SOURCE_QWEN
    if intent == VEMA_INTENT:
        return SOURCE_MAESTRO
    if intent and intent not in _REJECT_LABELS:
        return SOURCE_TOOL
    return SOURCE_NONE


def is_timeout_reason(reason: str | None) -> bool:
    text = (reason or "").casefold()
    return any(marker in text for marker in _TIMEOUT_MARKERS)


def normalize_answer_text(text: str | None) -> str:
    """Strip; keep Unicode; collapse nothing beyond outer whitespace."""
    if text is None:
        return ""
    return str(text).strip()



def _is_system_context_reject(result_text: str | None) -> bool:
    """Empty/disabled buffer messages are system status, not a model failure."""
    text = (result_text or "").casefold()
    return "context buffer" in text or "temporal context" in text


def build_response_panel(
    *,
    state: str,
    intent: str | None,
    result_text: str | None,
    executed: bool = False,
) -> ResponsePanelView:
    """Classify outcome into panel phase/source/text.

    Non-generative paths return idle so Last action keeps tool status while
    VEGA Response stays reserved for LLM-facing replies.
    """
    source = classify_source(intent, executed=executed)
    label = _SOURCE_LABELS.get(source, "")
    raw = normalize_answer_text(result_text)
    state_l = (state or "").strip()

    if source == SOURCE_TOOL or source == SOURCE_NONE:
        return ResponsePanelView(
            phase=PHASE_IDLE,
            source=source,
            text="",
            label=label if source == SOURCE_TOOL else "",
            show_answer=False,
        )

    # Generative / Maestro path.
    if state_l in {"Completed", "Preview"}:
        if not raw:
            return ResponsePanelView(
                phase=PHASE_FAILED,
                source=source,
                text="Empty reply from model",
                label=label,
                show_answer=True,
            )
        return ResponsePanelView(
            phase=PHASE_COMPLETED,
            source=source,
            text=raw,
            label=label,
            show_answer=True,
        )

    if is_timeout_reason(raw) or state_l == "Timeout":
        return ResponsePanelView(
            phase=PHASE_TIMEOUT,
            source=source,
            text=raw or "Request timed out",
            label=label,
            show_answer=True,
        )

    if state_l in {"Error", "Rejected", "Cancelled"}:
        if intent == CONTEXT_INTENT and _is_system_context_reject(raw):
            return ResponsePanelView(
                phase=PHASE_COMPLETED,
                source=SOURCE_NONE,
                text=raw or state_l,
                label="System",
                show_answer=True,
            )
        return ResponsePanelView(
            phase=PHASE_FAILED,
            source=source,
            text=raw or state_l,
            label=label,
            show_answer=True,
        )

    return ResponsePanelView(
        phase=PHASE_FAILED,
        source=source,
        text=raw or state_l or "Unknown response state",
        label=label,
        show_answer=True,
    )


def apply_if_current(
    active_token: int,
    incoming_token: int,
    payload: ResponsePanelView,
) -> ResponsePanelView | None:
    """Stale-guard helper: ignore panel updates from older requests."""
    if incoming_token != active_token:
        return None
    return payload
