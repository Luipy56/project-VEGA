"""Deterministic literal-speech routing for explicit ``Say <text>`` requests."""

from __future__ import annotations

import re

_SAY_RE = re.compile(
    r"^\s*(?:please\s+)?say\s+(?P<body>.+?)\s*$",
    flags=re.IGNORECASE | re.DOTALL,
)
_DIGIT_WORDS = {
    "0": "zero",
    "1": "one",
    "2": "two",
    "3": "three",
    "4": "four",
    "5": "five",
    "6": "six",
    "7": "seven",
    "8": "eight",
    "9": "nine",
}
_PURE_NUMERIC = re.compile(r"^[\d\s\-./:]+$")


def parse_literal_say(user_text: str) -> str | None:
    """Return the payload of an explicit Say request, or None."""
    raw = (user_text or "").strip()
    if not raw:
        return None
    m = _SAY_RE.match(raw)
    if not m:
        return None
    body = (m.group("body") or "").strip()
    if not body:
        return None
    # Strip one layer of matching quotes.
    if len(body) >= 2 and body[0] == body[-1] and body[0] in {"'", '"', "`"}:
        body = body[1:-1].strip()
    return body or None


def expand_digit_readback(text: str) -> str | None:
    """Digit-by-digit English readback for numeric-only utterances.

    Returns None when the text is not a numeric-only payload.
    """
    s = (text or "").strip()
    if not s or not _PURE_NUMERIC.match(s):
        return None
    digits = [ch for ch in s if ch.isdigit()]
    if not digits:
        return None
    return " ".join(_DIGIT_WORDS[d] for d in digits)


def format_literal_say(payload: str) -> tuple[str, str]:
    """Return (display_text, speak_text) for a Say payload.

    Display and speech match. Numeric-only payloads become digit readback.
    """
    body = (payload or "").strip()
    if not body:
        return "", ""
    readback = expand_digit_readback(body)
    if readback is not None:
        return readback, readback
    # Light polish: ensure a terminal period for short phrases without punctuation.
    display = body
    if display[-1] not in ".!?":
        display = display + "."
    return display, display
