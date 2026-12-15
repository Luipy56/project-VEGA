"""Assistant output language / spoken-first preferences (local, reversible)."""

from __future__ import annotations

import re
import unicodedata
from typing import Any


DEFAULT_ASSISTANT_LANGUAGE = "en"

_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U00002600-\U000027BF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001FA00-\U0001FAFF"
    "]+",
    flags=re.UNICODE,
)
_EMOTICON_RE = re.compile(
    r"(?<!\w)(?:[:;=8][-^]?[)(/\\|DpPOo]|[)(/\\|D][-^]?[:;=8]|<3|\^_\^|\^\^)(?!\w)"
)
_MD_HEADING = re.compile(r"^#{1,6}\s+", re.MULTILINE)
_MD_BOLD = re.compile(r"(\*\*|__)(.*?)\1")
_MD_ITALIC = re.compile(r"(?<!\w)(\*|_)(.*?)\1(?!\w)")
_MD_BULLET = re.compile(r"(?m)^\s*[-*•]\s+")
_MULTI_SPACE = re.compile(r"[ \t]{2,}")

# Lightweight Spanish prose markers (not for deleting meaningful EN tech words).
_ES_MARKERS = re.compile(
    r"(?i)\b("
    r"qué|que|cómo|como|por qué|porque|también|tambien|está|esta|están|estan|"
    r"hola|gracias|buenos|buenas|sí|si|pero|para|con|una|unos|unas|los|las|"
    r"el|la|de|del|al|es|son|hay|puede|pueden|hacer|tiene|tienen|docker\s+es|"
    r"sirve|explica|mejor|respuesta|usuario"
    r")\b"
)


def assistant_output_language(prompt_config: dict[str, Any] | None = None) -> str:
    """Persistent local preference: assistant spoken+typed replies language.

    Spanish (or other) user input remains valid for STT and routing. This does
    not translate input; it only constrains VEGA's own replies.
    """
    if not isinstance(prompt_config, dict):
        return DEFAULT_ASSISTANT_LANGUAGE
    ui = prompt_config.get("ui") if isinstance(prompt_config.get("ui"), dict) else {}
    agent = prompt_config.get("agent") if isinstance(prompt_config.get("agent"), dict) else {}
    raw = (
        ui.get("assistant_language")
        or agent.get("assistant_language")
        or prompt_config.get("assistant_language")
        or DEFAULT_ASSISTANT_LANGUAGE
    )
    lang = str(raw or DEFAULT_ASSISTANT_LANGUAGE).strip().casefold()
    if lang in {"en", "english"}:
        return "en"
    if lang in {"es", "spanish", "español", "espanol"}:
        return "es"
    return DEFAULT_ASSISTANT_LANGUAGE


def strip_emoji_and_markup(text: str) -> str:
    """Remove emoji/emoticons/Markdown chrome without deleting prose words."""
    s = text or ""
    s = _EMOJI_RE.sub("", s)
    s = _EMOTICON_RE.sub("", s)
    # Drop leftover variation selectors / dingbats
    s = "".join(
        ch
        for ch in s
        if unicodedata.category(ch) not in {"So", "Sk"} or ch in {"%", "$", "€", "£"}
    )
    s = _MD_HEADING.sub("", s)
    s = _MD_BOLD.sub(r"\2", s)
    s = _MD_ITALIC.sub(r"\2", s)
    s = _MD_BULLET.sub("", s)
    s = s.replace("`", "")
    s = _MULTI_SPACE.sub(" ", s)
    return s.strip()


def looks_non_english_prose(text: str) -> bool:
    """Heuristic: Spanish-leaning user-facing prose (not a translator)."""
    s = (text or "").strip()
    if not s:
        return False
    if re.search(r"[¿¡áéíóúñüÁÉÍÓÚÑÜ]", s):
        return True
    hits = len(_ES_MARKERS.findall(s))
    words = re.findall(r"[A-Za-zÁÉÍÓÚÑÜáéíóúñü]+", s)
    if not words:
        return False
    # Several Spanish function words vs short EN answers.
    return hits >= 3 and hits / max(1, len(words)) >= 0.18


def enforce_assistant_prose(
    text: str,
    *,
    language: str = "en",
    prompt_config: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Final user-facing boundary: style cleanup + English policy flag.

    Does not run a second LLM. Emoji/markup are stripped. Non-English prose is
    flagged and replaced with a short English recovery line (never silent
    deletion of arbitrary tokens inside an otherwise-English answer).
    """
    del prompt_config  # reserved for future preference hooks
    raw = text or ""
    cleaned = strip_emoji_and_markup(raw)
    meta: dict[str, Any] = {
        "emoji_or_markup_stripped": cleaned != (raw.strip()),
        "language_policy": language,
        "non_english_prose": False,
        "replaced_with_fallback": False,
    }
    if language == "en" and looks_non_english_prose(cleaned):
        meta["non_english_prose"] = True
        meta["replaced_with_fallback"] = True
        cleaned = (
            "I need to answer in English. Please ask again, and I will reply in English."
        )
    return cleaned, meta
