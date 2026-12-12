"""Wake-word gate for VEGA.

Match a complete wake token as a whole word anywhere in the finalized
utterance, then strip the first match to produce the command. Mid-token
matches like "Veganos" / "Jarvisville" do not activate. Multiple wake names
in one utterance strip once only (no duplicate dispatch).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

# Central wake-word names (Always Listening + Extended Voice + Speech hints).
# Do not add ASR guesses like "pega" / "ve a".
WAKE_WORDS: tuple[str, ...] = ("vega", "jarvis")

# Backward-compatible aliases for callers that still pass wake=/aliases=.
DEFAULT_WAKE = WAKE_WORDS[0]
DEFAULT_ALIASES: tuple[str, ...] = WAKE_WORDS[1:]


@dataclass(frozen=True)
class WakeDecision:
    activated: bool
    command: str | None
    reason: str


_PUNCT_STRIP = " \t\r\n\"\'«»¿¡.,:;!?-"


def _wake_tokens(
    *,
    wake_words: Sequence[str] | None,
    wake: str | None,
    aliases: Sequence[str] | None,
) -> list[str]:
    if wake_words is not None:
        return [t for t in wake_words if t]
    primary = DEFAULT_WAKE if wake is None else wake
    extra = DEFAULT_ALIASES if aliases is None else tuple(aliases)
    return [t for t in (primary, *extra) if t]


def extract_command(
    text: str,
    *,
    wake_words: Sequence[str] | None = None,
    wake: str | None = None,
    aliases: Sequence[str] | None = None,
    min_chars: int = 2,
) -> WakeDecision:
    raw = (text or "").strip()
    if not raw:
        return WakeDecision(False, None, "empty")

    tokens = _wake_tokens(wake_words=wake_words, wake=wake, aliases=aliases)
    if not tokens:
        return WakeDecision(False, None, "no_wake")
    # Longer tokens first so "oye jarvis" style multi-word can be added later
    # without shadowing shorter names; today all are single tokens.
    ordered = sorted({t.casefold() for t in tokens}, key=len, reverse=True)
    alt = "|".join(re.escape(t) for t in ordered)
    pattern = re.compile(rf"(?<![A-Za-z0-9_])({alt})(?![A-Za-z0-9_])", re.IGNORECASE)
    m = pattern.search(raw)
    if not m:
        return WakeDecision(False, None, "no_wake")

    rest = (raw[: m.start()] + raw[m.end() :]).strip(_PUNCT_STRIP)
    rest = re.sub(r"\s{2,}", " ", rest).strip(_PUNCT_STRIP)
    if not rest:
        return WakeDecision(False, None, "wake_only")
    if len(rest) < min_chars:
        return WakeDecision(False, None, "too_short")
    return WakeDecision(True, rest, "ok")
