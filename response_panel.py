"""VEGA Response panel classification (offline-testable).

Maps a CommandOutcome-like object to a compact panel payload so the Liquid
Glass UI can show Qwen / Maestro replies without a second inference call.

Orchestration (FEAT 2505) adds Thinking / Retrieving / Finalizing phases.
Only the final validated answer is user-visible; intermediate
``need_more_context`` drafts never become panel text.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from context.intent_route import GENERAL_INTENT
from context.retrieve import DEFAULT_ESTIMATED_CHARS_PER_TOKEN
from context.router import CONTEXT_INTENT, VEMA_INTENT

PHASE_IDLE = "idle"
PHASE_THINKING = "thinking"
PHASE_RETRIEVING = "retrieving"
PHASE_FINALIZING = "finalizing"
PHASE_GENERATING = "generating"  # legacy alias → same UI as thinking
PHASE_COMPLETED = "completed"
PHASE_FAILED = "failed"
PHASE_TIMEOUT = "timeout"

# Orchestrator on_phase names (context.orchestrate).
ORCH_PHASE_THINKING = "thinking"
ORCH_PHASE_RETRIEVING = "retrieving"
ORCH_PHASE_FINALIZING = "finalizing"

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

_IN_PROGRESS_PHASES = frozenset(
    {
        PHASE_THINKING,
        PHASE_RETRIEVING,
        PHASE_FINALIZING,
        PHASE_GENERATING,
    }
)

_ORCH_TO_PANEL = {
    ORCH_PHASE_THINKING: PHASE_THINKING,
    ORCH_PHASE_RETRIEVING: PHASE_RETRIEVING,
    ORCH_PHASE_FINALIZING: PHASE_FINALIZING,
}

_PHASE_PLACEHOLDERS = {
    PHASE_THINKING: "Thinking…",
    PHASE_RETRIEVING: "Retrieving additional context…",
    PHASE_FINALIZING: "Finalizing…",
    PHASE_GENERATING: "Thinking…",
}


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


def is_in_progress_phase(phase: str | None) -> bool:
    return (phase or "").strip().casefold() in _IN_PROGRESS_PHASES


def map_orch_phase(orch_phase: str | None) -> str:
    """Map orchestrator phase name → panel phase (unknown → thinking)."""
    key = (orch_phase or "").strip().casefold()
    if key in _ORCH_TO_PANEL:
        return _ORCH_TO_PANEL[key]
    if key == PHASE_GENERATING:
        return PHASE_THINKING
    return PHASE_THINKING


def placeholder_for_phase(phase: str | None) -> str:
    """Status text for in-progress phases (never an LLM draft)."""
    key = (phase or "").strip().casefold()
    return _PHASE_PLACEHOLDERS.get(key, "Thinking…")


def estimate_tokens(
    char_count: int,
    *,
    chars_per_token: int = DEFAULT_ESTIMATED_CHARS_PER_TOKEN,
) -> int:
    """Rough token estimate from character count (no private text retained)."""
    n = max(0, int(char_count))
    cpt = max(1, int(chars_per_token))
    if n == 0:
        return 0
    return (n + cpt - 1) // cpt


def build_orch_diagnostics(
    *,
    route: str | None = None,
    model: str | None = None,
    iterations: int | None = None,
    context_chars: int | None = None,
    estimated_tokens: int | None = None,
    latency_ms: float | None = None,
    final_status: str | None = None,
    phases: tuple[str, ...] | list[str] | None = None,
    reason: str | None = None,
    prompt_version: str | None = None,
) -> dict[str, Any]:
    """Details-safe orchestration diagnostics (no buffer / prompt text)."""
    out: dict[str, Any] = {
        "orch_route": route,
        "orch_model": (model or "").strip() or None,
        "orch_iterations": iterations,
        "orch_context_chars": context_chars,
        "orch_estimated_tokens": estimated_tokens,
        "orch_latency_ms": None if latency_ms is None else round(float(latency_ms), 1),
        "orch_final_status": final_status,
        "orch_phases": list(phases) if phases else [],
        "orch_reason": (reason or "").strip() or None,
        "orch_prompt_version": (prompt_version or "").strip() or None,
    }
    return out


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
