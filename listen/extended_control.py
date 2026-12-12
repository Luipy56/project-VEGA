"""Deterministic Extended Voice Request control phrases (not Laya / not Qwen).

Detect start / finish / cancel on normalized ASR finals. Content mid-sentence is
never treated as start; finish may trail content on the last fragment.

Wake names come from ``listen.wake.WAKE_WORDS`` (VEGA + JARVIS).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from listen.wake import WAKE_WORDS

ControlKind = Literal["start", "finish", "cancel", "none"]


@dataclass(frozen=True)
class ControlDecision:
    kind: ControlKind
    """Remainder before a trailing finish phrase (original casing); empty if none."""
    content: str = ""
    reason: str = ""


def _fold(text: str) -> str:
    raw = (text or "").strip()
    if not raw:
        return ""
    nfd = unicodedata.normalize("NFD", raw.casefold())
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def _collapse(text: str) -> str:
    folded = _fold(text)
    folded = folded.replace("¿", "").replace("¡", "")
    folded = re.sub(r"[\"\'«»]", "", folded)
    folded = re.sub(r"\s+", " ", folded).strip()
    return folded


_WAKE_ALT = "|".join(re.escape(w) for w in WAKE_WORDS)
_WAKE_ONLY = frozenset(WAKE_WORDS)


_START = (
    re.compile(rf"^({_WAKE_ALT})\s*[,:]?\s*escucha\s+esto\s*[.!?]*$"),
    re.compile(rf"^escucha\s*[,:]?\s*({_WAKE_ALT})\s*[.!?]*$"),
    re.compile(rf"^escuchame\s*[,:]?\s*({_WAKE_ALT})\s*[.!?]*$"),
    re.compile(rf"^escucha\s+esto\s*[,:]?\s*({_WAKE_ALT})\s*[.!?]*$"),
)

_CANCEL = re.compile(rf"^({_WAKE_ALT})\s*[,:]?\s*cancela(?:r)?\s*[.!?]*$")
_FINISH_FULL = re.compile(rf"^({_WAKE_ALT})\s*[,:]?\s*he\s+terminado\s*[.!?]*$")
_FINISH_TRAIL_WAKE_ORIG = re.compile(
    rf"^(?P<body>.+?)\s+({_WAKE_ALT})\s*[,:]?\s*he\s+terminado\s*[.!?]*$",
    re.IGNORECASE,
)
_FINISH_TRAIL_ORIG = re.compile(
    r"^(?P<body>.+?)\s+he\s+terminado\s*[.!?]*$",
    re.IGNORECASE,
)

# After Apple wake-only arm, the next final may be only the start remainder.
_START_REMAINDER = (
    re.compile(r"^escucha\s+esto\s*[.!?]*$"),
    re.compile(r"^escuchame\s*[.!?]*$"),
)


def is_start_remainder(text: str) -> bool:
    """True when text completes Extended start after a wake-only arm.

    Apple silence restarts often emit ``VEGA`` / ``JARVIS`` then ``escucha esto``
    as two finals; without this, wake-arm would treat the remainder as a short
    command.
    """
    norm = _collapse(text)
    if not norm:
        return False
    return any(pat.match(norm) for pat in _START_REMAINDER)


def classify_control(text: str, *, capturing: bool = False) -> ControlDecision:
    """Classify a finalized ASR utterance for Extended Voice control.

    When ``capturing`` is False, only start phrases match.
    When ``capturing`` is True, finish / cancel match; a start phrase is ignored
    (``none`` / ``start_while_capturing``) so it is not appended as content.
    """
    raw = (text or "").strip()
    if not raw:
        return ControlDecision("none", reason="empty")
    norm = _collapse(raw)
    if not norm:
        return ControlDecision("none", reason="empty")

    if capturing:
        if _CANCEL.match(norm):
            return ControlDecision("cancel", reason="cancel")
        if _FINISH_FULL.match(norm):
            return ControlDecision("finish", content="", reason="finish")
        m = _FINISH_TRAIL_WAKE_ORIG.match(raw)
        if m:
            body = (m.group("body") or "").strip(" \t,.;:!?-\"\'«»¿¡")
            return ControlDecision("finish", content=body, reason="finish_trail")
        m = _FINISH_TRAIL_ORIG.match(raw)
        if m:
            body = (m.group("body") or "").strip(" \t,.;:!?-\"\'«»¿¡")
            if body and _collapse(body) not in _WAKE_ONLY:
                return ControlDecision("finish", content=body, reason="finish_trail")
        for pat in _START:
            if pat.match(norm):
                return ControlDecision("none", reason="start_while_capturing")
        return ControlDecision("none", reason="content")

    for pat in _START:
        if pat.match(norm):
            return ControlDecision("start", reason="start")
    return ControlDecision("none", reason="not_control")
