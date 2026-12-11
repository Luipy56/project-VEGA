"""Tiny config.toml helpers for Always Listening prefs."""

from __future__ import annotations

import re
from pathlib import Path

ALLOWED_LOCALES = {
    "es_ES": "Español",
    "en_US": "English",
}

ALLOWED_ENGINES = {
    "apple": "Apple Speech",
    "whisper": "MLX Whisper + VAD",
}


def normalize_locale(locale: str) -> str:
    key = (locale or "").strip().replace("-", "_")
    if key in ALLOWED_LOCALES:
        return key
    low = key.lower()
    mapping = {
        "es": "es_ES",
        "es_es": "es_ES",
        "en": "en_US",
        "en_us": "en_US",
        "ca": "es_ES",
        "ca_es": "es_ES",
        "mx": "es_ES",
        "es_mx": "es_ES",
    }
    return mapping.get(low, "es_ES")


def normalize_engine(engine: str) -> str:
    key = (engine or "").strip().lower().replace("-", "_")
    aliases = {
        "apple": "apple",
        "speech": "apple",
        "sfspeech": "apple",
        "sfspeechrecognizer": "apple",
        "whisper": "whisper",
        "whisper_vad": "whisper",
        "mlx": "whisper",
        "mlx_whisper": "whisper",
    }
    return aliases.get(key, "apple")


def update_always_listen_toml(
    path: Path,
    *,
    locale: str | None = None,
    on_device: bool | None = None,
    engine: str | None = None,
) -> None:
    text = path.read_text(encoding="utf-8")
    if "[always_listen]" not in text:
        text += "\n[always_listen]\n"

    def _set_str(key: str, value: str) -> None:
        nonlocal text
        pattern = r"(?m)^" + re.escape(key) + r"\s*=\s*\".*\"\s*$"
        line = f'{key} = "{value}"'
        if re.search(pattern, text):
            text = re.sub(pattern, line, text, count=1)
        else:
            text = text.replace("[always_listen]", f"[always_listen]\n{line}", 1)

    def _set_bool(key: str, value: bool) -> None:
        nonlocal text
        lit = "true" if value else "false"
        pattern = r"(?m)^" + re.escape(key) + r"\s*=\s*.*$"
        line = f"{key} = {lit}"
        if re.search(pattern, text):
            text = re.sub(pattern, line, text, count=1)
        else:
            text = text.replace("[always_listen]", f"[always_listen]\n{line}", 1)

    if locale is not None:
        _set_str("locale", normalize_locale(locale))
    if on_device is not None:
        _set_bool("on_device", bool(on_device))
    if engine is not None:
        _set_str("engine", normalize_engine(engine))
    path.write_text(text, encoding="utf-8")
