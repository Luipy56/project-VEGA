"""Distinguish local OS commands from Maestro-delegation candidates.

Unsupported local actions (e.g. Open Safari) must never become implicit
``maestro_work``. Explicit Maestro wording still routes to VEMA.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Apps VEGA can drive today via Laya tools.
_SUPPORTED_LOCAL_APPS = frozenset(
    {
        "chrome",
        "google chrome",
        "terminal",
        "finder",
        "el finder",
    }
)

# Common unsupported apps (not exhaustive; pattern + heuristics also apply).
_KNOWN_UNSUPPORTED_APPS = frozenset(
    {
        "safari",
        "firefox",
        "slack",
        "docker",
        "teams",
        "arc",
        "notion",
        "spotify",
        "vscode",
        "vs code",
        "code",
        "mail",
        "messages",
        "whatsapp",
        "telegram",
        "discord",
        "zoom",
        "figma",
        "photoshop",
        "preview",
        "notes",
        "calendar",
        "photos",
        "music",
        "itunes",
        "edge",
        "brave",
        "opera",
        "vlc",
        "obsidian",
        "iterm",
        "iterm2",
    }
)

_OPEN_VERB = re.compile(
    r"^\s*(?:"
    r"open|launch|start|focus|switch\s+to|bring\s+up|show|abre|abra|abrir|"
    r"lanza|lanzar|pon|muéstrame|muestrame|ensena|enseña"
    r")\s+",
    re.IGNORECASE,
)

_EXPLICIT_MAESTRO = re.compile(
    r"\b(?:"
    r"maestro|ask\s+maestro|tell\s+maestro|delegate|investigat|"
    r"pide(?:le)?\s+a\s+maestro|que\s+maestro|"
    r"implement|implementa|add\s+support|añade\s+soporte|anade\s+soporte|"
    r"project|proyecto|rtf\.de|helio|session|sesión|sesion"
    r")\b",
    re.IGNORECASE,
)

_VOLUME_CUES = re.compile(
    r"\b(volume|volumen|mute|silenci|louder|quieter|sube|baja)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class LocalCapabilityDecision:
    """Host-side classification for local vs Maestro routing."""

    kind: str  # supported_local | unsupported_local | not_local | explicit_maestro
    app: str = ""
    reason: str = ""
    user_message_en: str = ""
    user_message_es: str = ""


def _normalize_app(token: str) -> str:
    t = re.sub(r"[.!?,;:]+$", "", (token or "").strip().casefold())
    t = re.sub(r"\s+", " ", t)
    return t


def _extract_open_target(text: str) -> str | None:
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    m = _OPEN_VERB.match(cleaned)
    if not m:
        return None
    rest = cleaned[m.end() :].strip()
    if not rest:
        return None
    # Drop trailing polite fluff.
    rest = re.sub(
        r"\b(please|por\s+favor|please\.|ahora|now)\b",
        "",
        rest,
        flags=re.IGNORECASE,
    ).strip()
    rest = re.sub(r"[.!?,;:]+$", "", rest).strip()
    # Keep first 1–3 tokens as app name.
    parts = rest.split()
    if not parts:
        return None
    if len(parts) >= 2 and parts[0].casefold() in {"google", "vs", "el", "la", "the"}:
        return _normalize_app(" ".join(parts[:2]))
    return _normalize_app(parts[0])


def looks_spanish(text: str) -> bool:
    t = (text or "").casefold()
    return any(
        w in t
        for w in (
            "abre",
            "abra",
            "abrir",
            "lanza",
            "muéstrame",
            "muestrame",
            "por favor",
            "aplicación",
            "aplicacion",
        )
    )


def classify_local_capability(text: str) -> LocalCapabilityDecision:
    """Classify whether text is a local OS command VEGA can/cannot run."""
    cleaned = (text or "").strip()
    if not cleaned:
        return LocalCapabilityDecision(kind="not_local", reason="empty")

    if _EXPLICIT_MAESTRO.search(cleaned) and not (
        _OPEN_VERB.match(cleaned)
        and _extract_open_target(cleaned) in _KNOWN_UNSUPPORTED_APPS
        and "maestro" not in cleaned.casefold()
        and "implement" not in cleaned.casefold()
        and "support" not in cleaned.casefold()
        and "soporte" not in cleaned.casefold()
    ):
        # "Ask Maestro to implement Safari support" → Maestro, not local.
        if re.search(
            r"\b(maestro|investigat|implement|project|proyecto|session)\b",
            cleaned,
            re.IGNORECASE,
        ):
            return LocalCapabilityDecision(
                kind="explicit_maestro",
                reason="explicit Maestro / project wording",
            )

    if _VOLUME_CUES.search(cleaned) and not _OPEN_VERB.match(cleaned):
        return LocalCapabilityDecision(kind="not_local", reason="volume-like")

    app = _extract_open_target(cleaned)
    if app is None:
        return LocalCapabilityDecision(kind="not_local", reason="no open-app shape")

    if app in _SUPPORTED_LOCAL_APPS:
        return LocalCapabilityDecision(
            kind="supported_local",
            app=app,
            reason=f"supported local app {app}",
        )

    # Unknown / known-unsupported open targets → unsupported local.
    en = (
        f"I cannot open {app!r} yet. "
        "VEGA currently supports Chrome, Terminal, Finder, and volume controls. "
        "This is a local limitation — I will not send it to Maestro."
    )
    es = (
        f"Todavía no puedo abrir {app!r}. "
        "VEGA admite Chrome, Terminal, Finder y control de volumen. "
        "Es una limitación local; no lo enviaré a Maestro."
    )
    return LocalCapabilityDecision(
        kind="unsupported_local",
        app=app,
        reason=f"unsupported local app {app}",
        user_message_en=en,
        user_message_es=es,
    )


def is_unsupported_local_command(text: str) -> bool:
    return classify_local_capability(text).kind == "unsupported_local"


def unsupported_local_user_message(text: str) -> str:
    decision = classify_local_capability(text)
    if decision.kind != "unsupported_local":
        return ""
    if looks_spanish(text):
        return decision.user_message_es or decision.user_message_en
    return decision.user_message_en


def maestro_work_blocked_for_local(text: str) -> str | None:
    """If maestro_work must be refused for this user text, return error reason."""
    decision = classify_local_capability(text)
    if decision.kind == "unsupported_local":
        return decision.reason or "unsupported_local_command"
    return None
