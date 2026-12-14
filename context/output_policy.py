"""Assistant output language / spoken-first preferences (local, reversible)."""

from __future__ import annotations

from typing import Any


DEFAULT_ASSISTANT_LANGUAGE = "en"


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
