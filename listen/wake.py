"""Wake-word gate for VEGA.

Stricter than Swabble's contains() match: require the wake token near the
start of the utterance so incidental mentions do not activate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

DEFAULT_WAKE = "vega"
DEFAULT_ALIASES: tuple[str, ...] = ()


@dataclass(frozen=True)
class WakeDecision:
    activated: bool
    command: str | None
    reason: str


_PUNCT = r"[\"'«»¿¡.,:;!?\-–—]*"
# Allow brief filler before wake: optional leading punct/whitespace only.
_WAKE_AT_START = re.compile(
    rf"^\s*{_PUNCT}\s*(?P<wake>vega)\b\s*{_PUNCT}\s*(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)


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

    tokens = [wake, *aliases]
    # Build alternation safely for simple alphabetic tokens
    alt = "|".join(re.escape(t) for t in tokens if t)
    pattern = re.compile(
        rf"^\s*{_PUNCT}\s*(?P<wake>{alt})\b\s*{_PUNCT}\s*(?P<rest>.*)$",
        re.IGNORECASE | re.DOTALL,
    )
    m = pattern.match(raw)
    if not m:
        # incidental mid-sentence mention
        lowered = raw.lower()
        if any(t.lower() in lowered for t in tokens):
            return WakeDecision(False, None, "incidental")
        return WakeDecision(False, None, "no_wake")

    rest = (m.group("rest") or "").strip(" \t\r\n\"'«»¿¡.,:;!?-")
    if not rest:
        return WakeDecision(False, None, "wake_only")
    if len(rest) < min_chars:
        return WakeDecision(False, None, "too_short")
    return WakeDecision(True, rest, "ok")
