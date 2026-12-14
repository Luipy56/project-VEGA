"""Opt-in local TTS / speech-pipeline diagnostics (never records mic)."""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

_lock = threading.RLock()
_turn_id = ""
_chunk_seq = 0


def tts_debug_enabled(prompt_config: dict[str, Any] | None = None) -> bool:
    env = (os.environ.get("VEGA_TTS_DEBUG") or "").strip().casefold()
    if env in {"1", "true", "yes", "on"}:
        return True
    if env in {"0", "false", "no", "off"}:
        return False
    if isinstance(prompt_config, dict):
        block = prompt_config.get("tts") if isinstance(prompt_config.get("tts"), dict) else {}
        if "debug" in block:
            return bool(block.get("debug"))
    return False


def begin_tts_debug_turn(*, conversation_id: str = "", turn_id: str = "") -> str:
    global _turn_id, _chunk_seq
    with _lock:
        _turn_id = (turn_id or uuid.uuid4().hex[:12]).strip()
        _chunk_seq = 0
        return _turn_id


def _root() -> Path:
    raw = (os.environ.get("VEGA_TTS_DEBUG_DIR") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path(__file__).resolve().parents[1] / "logs" / "tts-debug"


def record_tts_chunk(
    *,
    text: str,
    kind: str,
    conversation_id: str = "",
    turn_id: str = "",
    wav_path: Path | str | None = None,
    meta: dict[str, Any] | None = None,
    prompt_config: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Persist exact TTS input (+ optional wav copy). Mic audio is never stored."""
    if not tts_debug_enabled(prompt_config):
        return None
    global _chunk_seq
    with _lock:
        tid = (turn_id or _turn_id or uuid.uuid4().hex[:12]).strip()
        _chunk_seq += 1
        seq = _chunk_seq
    day = time.strftime("%Y-%m-%d")
    base = _root() / day / tid
    base.mkdir(parents=True, exist_ok=True)
    payload = {
        "ts": time.time(),
        "conversation_id": conversation_id or "",
        "turn_id": tid,
        "chunk_seq": seq,
        "kind": kind,
        "text": text,
        "text_len": len(text or ""),
        "meta": dict(meta or {}),
    }
    if wav_path:
        src = Path(wav_path)
        if src.is_file():
            dest = base / f"{seq:03d}_{kind}.wav"
            try:
                shutil.copy2(src, dest)
                payload["wav"] = str(dest)
            except OSError as exc:
                payload["wav_error"] = str(exc)
    line_path = base / "chunks.jsonl"
    with line_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return payload
