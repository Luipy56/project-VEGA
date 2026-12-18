"""Assistant output language / spoken-first preferences (local, reversible)."""

from __future__ import annotations

import re
import time
import unicodedata
from typing import Any, Callable


DEFAULT_ASSISTANT_LANGUAGE = "en"

# Explicit failure after a failed policy retry - not a substantive answer.
ENGLISH_POLICY_ERROR = (
    "I could not produce a valid English answer for that request. "
    "Please ask again."
)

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
_INLINE_CODE = re.compile(r"`([^`]+)`")
_MULTI_SPACE = re.compile(r"[ \t]{2,}")

_ES_MARKERS = re.compile(
    r"(?i)\b("
    r"qué|cómo|como|porque|también|tambien|está|están|estan|"
    r"hola|gracias|buenos|buenas|pero|para|unos|unas|"
    r"puede|pueden|hacer|tiene|tienen|docker\s+es|"
    r"sirve|explica|mejor|respuesta|usuario|contenedores|plataforma|"
    r"estoy|estamos|bien|soy|eres|somos|muy|hoy|ahora"
    r")\b"
)
_ES_SHORT_STRONG = re.compile(
    r"(?i)\b(hola|gracias|estoy|buenos|buenas|adiós|adios)\b"
)


def assistant_output_language(prompt_config: dict[str, Any] | None = None) -> str:
    """Persistent local preference: assistant spoken+typed replies language."""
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
    """Semantics-preserving cleanup: emoji/emoticons/Markdown chrome only.

    Keeps technical identifiers and code contents (inline code unwraps to text).
    """
    s = text or ""
    s = _EMOJI_RE.sub("", s)
    s = _EMOTICON_RE.sub("", s)
    # Dingbats / emoji presentation only - keep currency and letters.
    s = "".join(
        ch
        for ch in s
        if not (
            unicodedata.category(ch) in {"So", "Sk"}
            and ord(ch) > 127
            and ch not in {"%", "$", "€", "£", "°"}
        )
    )
    s = _MD_HEADING.sub("", s)
    s = _MD_BOLD.sub(r"\2", s)
    s = _MD_ITALIC.sub(r"\2", s)
    s = _MD_BULLET.sub("", s)
    s = _INLINE_CODE.sub(r"\1", s)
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
    # Short Spanish replies such as "Hola. Estoy bien." must not slip through.
    if len(words) <= 8 and _ES_SHORT_STRONG.search(s):
        return True
    return hits >= 3 and hits / max(1, len(words)) >= 0.18


def enforce_assistant_prose(
    text: str,
    *,
    language: str = "en",
    prompt_config: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Validate + light cleanup. Never invent a canned English success answer.

    Non-English prose is flagged as a policy failure for the caller to retry or
    surface an explicit error. Meaningful prose is not deleted.
    """
    del prompt_config
    raw = text or ""
    cleaned = strip_emoji_and_markup(raw)
    meta: dict[str, Any] = {
        "emoji_or_markup_stripped": cleaned != (raw.strip()),
        "language_policy": language,
        "non_english_prose": False,
        "policy_failed": False,
    }
    if language == "en" and looks_non_english_prose(cleaned):
        meta["non_english_prose"] = True
        meta["policy_failed"] = True
    return cleaned, meta


def resolve_english_prose(
    text: str,
    *,
    language: str = "en",
    regenerate: Callable[[str], str] | None = None,
    prompt_config: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Apply cleanup; on English policy failure, one bounded regenerate call.

    ``regenerate`` receives the cleaned invalid answer and must return a new
    candidate from the same model/context. Not invoked on the success path.
    """
    cleaned, meta = enforce_assistant_prose(
        text, language=language, prompt_config=prompt_config
    )
    meta = dict(meta)
    meta.update(
        {
            "retry_attempted": False,
            "retry_ok": False,
            "retry_failed": False,
            "retry_latency_s": None,
            "explicit_error": False,
        }
    )
    if language != "en" or not meta.get("policy_failed"):
        return cleaned, meta
    if regenerate is None:
        meta["explicit_error"] = True
        return ENGLISH_POLICY_ERROR, meta

    meta["retry_attempted"] = True
    t0 = time.perf_counter()
    try:
        retry_raw = regenerate(cleaned)
    except Exception as exc:  # noqa: BLE001
        meta["retry_latency_s"] = round(time.perf_counter() - t0, 3)
        meta["retry_failed"] = True
        meta["explicit_error"] = True
        meta["retry_error"] = f"{type(exc).__name__}: {exc}"
        return ENGLISH_POLICY_ERROR, meta
    meta["retry_latency_s"] = round(time.perf_counter() - t0, 3)
    retry_clean, retry_meta = enforce_assistant_prose(
        str(retry_raw or ""), language=language, prompt_config=prompt_config
    )
    meta["retry_emoji_or_markup_stripped"] = retry_meta.get("emoji_or_markup_stripped")
    if retry_meta.get("policy_failed"):
        meta["retry_failed"] = True
        meta["explicit_error"] = True
        return ENGLISH_POLICY_ERROR, meta
    meta["retry_ok"] = True
    meta["policy_failed"] = False
    meta["non_english_prose"] = False
    return retry_clean, meta
