"""Tiny config.toml helpers for Phase 2 [context] / [vema] / [tts] prefs."""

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


def _repair_glued_headers(text: str) -> str:
    """Split ``[section]key = value`` into a proper header line + key line."""
    return re.sub(r"(?m)^\[([^\]]+)\](?=\S)", r"[\1]\n", text)


def _section_header_matches(text: str, section: str) -> list[re.Match[str]]:
    """Proper ``[section]`` lines only (not glued ``[section]key``)."""
    return list(
        re.finditer(rf"(?m)^\[{re.escape(section)}\][^\S\n]*$", text)
    )


def _body_content_span_after_header(text: str, header: re.Match[str]) -> tuple[int, int]:
    """Return [start, end) of section body content (after header newline)."""
    pos = header.end()
    if pos < len(text) and text[pos] == "\n":
        pos += 1
    elif pos + 1 < len(text) and text[pos : pos + 2] == "\r\n":
        pos += 2
    nxt = re.search(r"(?m)^\[[^\]]+\][^\S\n]*$", text[pos:])
    body_end = pos + nxt.start() if nxt else len(text)
    return pos, body_end


def _merge_duplicate_sections(text: str, section: str) -> str:
    """Fold later ``[section]`` blocks into the first; drop duplicate headers."""
    matches = _section_header_matches(text, section)
    if len(matches) <= 1:
        return text

    first = matches[0]
    first_body_start, first_body_end = _body_content_span_after_header(text, first)
    body = text[first_body_start:first_body_end]
    existing_keys = {
        m.group(1)
        for m in re.finditer(r"(?m)^([A-Za-z0-9_.-]+)\s*=", body)
    }

    # Later duplicates first so removals do not shift earlier indices incorrectly
    # when applied from the end.
    extras: list[str] = []
    removals: list[tuple[int, int]] = []
    for header in matches[1:]:
        b_start, b_end = _body_content_span_after_header(text, header)
        dup_body = text[b_start:b_end]
        for line in dup_body.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            km = re.match(r"^([A-Za-z0-9_.-]+)\s*=", stripped)
            if not km:
                continue
            key = km.group(1)
            if key in existing_keys:
                continue
            extras.append(stripped)
            existing_keys.add(key)
        removals.append((header.start(), b_end))

    if extras:
        extra_block = "\n".join(extras) + "\n"
        if body and not body.endswith("\n"):
            body += "\n"
        body = body + extra_block

    # Remove duplicate sections from the end so indices stay valid.
    for start, end in reversed(removals):
        # Drop a blank line left behind when possible.
        cut_start = start
        if cut_start > 0 and text[cut_start - 1] == "\n":
            cut_start -= 1
        text = text[:cut_start] + text[end:]

    # Re-find first section after removals and rewrite its body.
    matches = _section_header_matches(text, section)
    if not matches:
        return text
    first = matches[0]
    b_start, b_end = _body_content_span_after_header(text, first)
    prefix = text[: first.start()] + f"[{section}]\n"
    suffix = text[b_end:]
    if body and not body.endswith("\n") and suffix:
        body += "\n"
    return prefix + body + suffix


def _normalize_section(text: str, section: str) -> str:
    """Repair glued headers and merge duplicate ``[section]`` blocks."""
    return _merge_duplicate_sections(_repair_glued_headers(text), section)


def _section_body_span(text: str, section: str) -> tuple[int, int] | None:
    """Return [start, end) of body *content* after ``[section]`` through next header.

    ``start`` is the first content byte (never the newline that ends the header
    line). Callers must rewrite ``[{section}]\\n`` + body themselves so keys
    cannot glue onto the header.
    """
    matches = _section_header_matches(text, section)
    if not matches:
        return None
    return _body_content_span_after_header(text, matches[0])


def _set_in_section(text: str, section: str, key: str, literal: str) -> str:
    """Set ``key = literal`` inside ``[section]`` only; create section if missing."""
    text = _normalize_section(text, section)
    header = f"[{section}]"
    matches = _section_header_matches(text, section)
    if not matches:
        if not text.endswith("\n"):
            text += "\n"
        text += f"\n{header}\n{key} = {literal}\n"
        return text

    first = matches[0]
    body_start, body_end = _body_content_span_after_header(text, first)
    body = text[body_start:body_end]
    pattern = rf"(?m)^{re.escape(key)}\s*=\s*.*$"
    line = f"{key} = {literal}"
    if re.search(pattern, body):
        body = re.sub(pattern, line, body, count=1)
    else:
        # Insert near the top of the section body; always after a real header NL.
        insert = line + "\n"
        if body.startswith("\n"):
            body = insert + body
        elif not body:
            body = insert
        else:
            body = insert + body
    prefix = text[: first.start()] + f"{header}\n"
    suffix = text[body_end:]
    if body and not body.endswith("\n") and suffix:
        body += "\n"
    return prefix + body + suffix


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


def update_ui_toml(
    path: Path,
    *,
    always_on_top: bool | None = None,
    presentation_mode: str | None = None,
    window_width: int | float | None = None,
    window_height: int | float | None = None,
    interaction_x: float | int | None = None,
    interaction_y: float | int | None = None,
    companion_x: float | int | None = None,
    companion_y: float | int | None = None,
) -> None:
    """Patch [ui] presentation keys in place; create the section if missing."""
    text = path.read_text(encoding="utf-8")
    if always_on_top is not None:
        text = _set_in_section(text, "ui", "always_on_top", _toml_bool(bool(always_on_top)))
    if presentation_mode is not None:
        mode = str(presentation_mode).strip().lower() or "interaction"
        text = _set_in_section(text, "ui", "presentation_mode", _toml_string(mode))
    if window_width is not None:
        text = _set_in_section(text, "ui", "window_width", _toml_number(int(window_width)))
    if window_height is not None:
        text = _set_in_section(text, "ui", "window_height", _toml_number(int(window_height)))
    if interaction_x is not None:
        text = _set_in_section(text, "ui", "interaction_x", _toml_number(float(interaction_x)))
    if interaction_y is not None:
        text = _set_in_section(text, "ui", "interaction_y", _toml_number(float(interaction_y)))
    if companion_x is not None:
        text = _set_in_section(text, "ui", "companion_x", _toml_number(float(companion_x)))
    if companion_y is not None:
        text = _set_in_section(text, "ui", "companion_y", _toml_number(float(companion_y)))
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


def update_tts_qwen3_toml(
    path: Path,
    *,
    enabled: bool | None = None,
) -> None:
    """Patch [tts_qwen3] enabled flag; create the section if missing."""
    text = path.read_text(encoding="utf-8")
    if enabled is not None:
        text = _set_in_section(
            text, "tts_qwen3", "enabled", _toml_bool(bool(enabled))
        )
    path.write_text(text, encoding="utf-8")


def update_generative_model_toml(path: Path, *, model: str) -> None:
    """Persist last-selected generative Ollama model into config.local.toml.

    Keeps [pydantic_ai].model, [context].ollama_model, and [agent_local].model
    aligned. Creates sections as needed.
    """
    cleaned = str(model or "").strip()
    if not cleaned:
        from context.generative_model import FALLBACK_MODEL

        cleaned = FALLBACK_MODEL
    if path.is_file():
        body = path.read_text(encoding="utf-8")
    else:
        body = "# Local VEGA overrides (gitignored).\n"
    body = _set_in_section(body, "pydantic_ai", "model", _toml_string(cleaned))
    body = _set_in_section(body, "context", "ollama_model", _toml_string(cleaned))
    body = _set_in_section(body, "agent_local", "model", _toml_string(cleaned))
    path.write_text(body, encoding="utf-8")
