"""Tiny config.toml helpers for Phase 2 [context] / [vema] / [tts] / [tts_rvc] prefs."""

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


def _toml_bool(value: bool) -> str:
    return "true" if value else "false"


def _toml_number(value: float | int) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _toml_string(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _section_body_span(text: str, section: str) -> tuple[int, int] | None:
    """Return [start, end) of the body after ``[section]`` through the next header."""
    header = re.search(rf"(?m)^\[{re.escape(section)}\]\s*$", text)
    if not header:
        return None
    body_start = header.end()
    nxt = re.search(r"(?m)^\[[^\]]+\]\s*$", text[body_start:])
    body_end = body_start + nxt.start() if nxt else len(text)
    return body_start, body_end


def _set_in_section(text: str, section: str, key: str, literal: str) -> str:
    """Set ``key = literal`` inside ``[section]`` only; create section if missing."""
    header = f"[{section}]"
    span = _section_body_span(text, section)
    if span is None:
        if not text.endswith("\n"):
            text += "\n"
        text += f"\n{header}\n{key} = {literal}\n"
        return text

    body_start, body_end = span
    body = text[body_start:body_end]
    pattern = rf"(?m)^{re.escape(key)}\s*=\s*.*$"
    line = f"{key} = {literal}"
    if re.search(pattern, body):
        body = re.sub(pattern, line, body, count=1)
    else:
        insert = line + "\n"
        if body and not body.startswith("\n"):
            insert = "\n" + insert
        body = insert + body
    return text[:body_start] + body + text[body_end:]


def update_context_toml(
    path: Path,
    *,
    enabled: bool | None = None,
    retention_seconds: float | None = None,
) -> None:
    """Patch [context] keys in place; create the section if missing."""
    text = path.read_text(encoding="utf-8")
    if enabled is not None:
        text = _set_in_section(text, "context", "enabled", _toml_bool(bool(enabled)))
    if retention_seconds is not None:
        text = _set_in_section(
            text, "context", "retention_seconds", _toml_number(float(retention_seconds))
        )
    path.write_text(text, encoding="utf-8")


def update_vema_toml(
    path: Path,
    *,
    enabled: bool | None = None,
    dry_run: bool | None = None,
    ollama_model: str | None = None,
) -> None:
    """Patch [vema] keys in place; create the section if missing.

    Transport stays read-only in Settings (stub display); not written here.
    """
    text = path.read_text(encoding="utf-8")
    if enabled is not None:
        text = _set_in_section(text, "vema", "enabled", _toml_bool(bool(enabled)))
    if dry_run is not None:
        text = _set_in_section(text, "vema", "dry_run", _toml_bool(bool(dry_run)))
    if ollama_model is not None:
        text = _set_in_section(text, "vema", "ollama_model", _toml_string(str(ollama_model)))
    path.write_text(text, encoding="utf-8")


def update_tts_toml(
    path: Path,
    *,
    enabled: bool | None = None,
    self_listening_protection: bool | None = None,
    listening_resume_delay_ms: int | float | None = None,
) -> None:
    """Patch [tts] keys in place; create the section if missing."""
    text = path.read_text(encoding="utf-8")
    if enabled is not None:
        text = _set_in_section(text, "tts", "enabled", _toml_bool(bool(enabled)))
    if self_listening_protection is not None:
        text = _set_in_section(
            text,
            "tts",
            "self_listening_protection",
            _toml_bool(bool(self_listening_protection)),
        )
    if listening_resume_delay_ms is not None:
        text = _set_in_section(
            text,
            "tts",
            "listening_resume_delay_ms",
            _toml_number(int(listening_resume_delay_ms)),
        )
    path.write_text(text, encoding="utf-8")


def update_tts_rvc_toml(
    path: Path,
    *,
    enabled: bool | None = None,
) -> None:
    """Patch [tts_rvc] enabled flag; create the section if missing."""
    text = path.read_text(encoding="utf-8")
    if enabled is not None:
        text = _set_in_section(
            text, "tts_rvc", "enabled", _toml_bool(bool(enabled))
        )
    path.write_text(text, encoding="utf-8")
