"""Tiny config.toml helpers for Phase 2 [context] prefs."""

from __future__ import annotations

import re
from pathlib import Path

# UI exposes minutes; config.toml stores seconds.
MIN_RETENTION_MINUTES = 1
MAX_RETENTION_MINUTES = 120
DEFAULT_RETENTION_MINUTES = 30


def clamp_retention_minutes(minutes: float | int) -> int:
    try:
        value = int(round(float(minutes)))
    except (TypeError, ValueError):
        value = DEFAULT_RETENTION_MINUTES
    return max(MIN_RETENTION_MINUTES, min(MAX_RETENTION_MINUTES, value))


def minutes_to_seconds(minutes: float | int) -> float:
    return float(clamp_retention_minutes(minutes) * 60)


def seconds_to_minutes(seconds: float | int) -> int:
    try:
        secs = float(seconds)
    except (TypeError, ValueError):
        secs = float(DEFAULT_RETENTION_MINUTES * 60)
    return clamp_retention_minutes(secs / 60.0)


def update_context_toml(
    path: Path,
    *,
    enabled: bool | None = None,
    retention_seconds: float | None = None,
) -> None:
    """Patch [context] keys in place; create the section if missing."""
    text = path.read_text(encoding="utf-8")
    if "[context]" not in text:
        text += "\n[context]\n"

    def _set_bool(key: str, value: bool) -> None:
        nonlocal text
        lit = "true" if value else "false"
        pattern = r"(?m)^" + re.escape(key) + r"\s*=\s*.*$"
        line = f"{key} = {lit}"
        if re.search(pattern, text):
            text = re.sub(pattern, line, text, count=1)
        else:
            text = text.replace("[context]", f"[context]\n{line}", 1)

    def _set_number(key: str, value: float | int) -> None:
        nonlocal text
        if isinstance(value, float) and value.is_integer():
            lit = str(int(value))
        else:
            lit = str(value)
        pattern = r"(?m)^" + re.escape(key) + r"\s*=\s*.*$"
        line = f"{key} = {lit}"
        if re.search(pattern, text):
            text = re.sub(pattern, line, text, count=1)
        else:
            text = text.replace("[context]", f"[context]\n{line}", 1)

    if enabled is not None:
        _set_bool("enabled", bool(enabled))
    if retention_seconds is not None:
        _set_number("retention_seconds", float(retention_seconds))
    path.write_text(text, encoding="utf-8")
