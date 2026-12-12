"""Wake-word gate for VEGA.

Match the complete wake token as a whole word anywhere in the finalized
utterance, then strip it to produce the command. Mid-token matches like
"Veganos" do not activate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

DEFAULT_WAKE = "vega"
DEFAULT_ALIASES: tuple[str, ...] = ("pega", "vega.", "hey vega", "ok vega")


@dataclass(frozen=True)
class WakeDecision:
    activated: bool
    command: str | None
    reason: str


_PUNCT_STRIP = " \t\r\n\"'«»¿¡.,:;!?-"


def extract_command(
    text: str,
    *,
    wake: str = DEFAULT_WAKE,
    aliases: tuple[str, ...] = DEFAULT_ALIASES,
    min_chars: int = 2,
) -> WakeDecision:
    raw = (text or "").strip()
    if not raw:
        return WakeDecision(False, None, "empty")

    tokens = [t for t in (wake, *aliases) if t]
    if not tokens:
        return WakeDecision(False, None, "no_wake")
    alt = "|".join(re.escape(t) for t in tokens)
    pattern = re.compile(rf"(?<![A-Za-z0-9_])({alt})(?![A-Za-z0-9_])", re.IGNORECASE)
    m = pattern.search(raw)
    if not m:
        return WakeDecision(False, None, "no_wake")

    rest = (raw[: m.start()] + raw[m.end() :]).strip(_PUNCT_STRIP)
    # Collapse leftover double spaces after removing the wake token.
    rest = re.sub(r"\s{2,}", " ", rest).strip(_PUNCT_STRIP)
    if not rest:
        return WakeDecision(False, None, "wake_only")
    if len(rest) < min_chars:
        return WakeDecision(False, None, "too_short")
    return WakeDecision(True, rest, "ok")
