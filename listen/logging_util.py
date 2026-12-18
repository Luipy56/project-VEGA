"""Structured JSON Lines logging for project-VEGA (daily dirs + size rotation)."""

from __future__ import annotations

import fcntl
import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
_LEGACY_DIR = ROOT / "logs"

DEFAULT_MAX_BYTES = int(os.environ.get("VEGA_LOG_MAX_BYTES", str(10 * 1024 * 1024)))
DEFAULT_KEEP = int(os.environ.get("VEGA_LOG_KEEP", "32"))
DEFAULT_DIR_MAX_BYTES = int(
    os.environ.get("VEGA_LOG_DIR_MAX_BYTES", str(500 * 1024 * 1024))
)
DEFAULT_RETENTION_DAYS = int(os.environ.get("VEGA_LOG_RETENTION_DAYS", "14"))

_SECRET_KEYS = {
    "token",
    "api_key",
    "apikey",
    "authorization",
    "password",
    "secret",
    "credential",
    "prompt",
    "user_text",
}

_COMPONENT_FILE = {
    "ui": "ui.jsonl",
    "always": "voice.jsonl",
    "listener_proc": "voice.jsonl",
    "whisper_proc": "voice.jsonl",
    "speech": "voice.jsonl",
    "listen": "voice.jsonl",
    "wake": "voice.jsonl",
    "orch": "agent.jsonl",
    "agent_local": "agent.jsonl",
    "pydantic_ai": "agent.jsonl",
    "ollama": "agent.jsonl",
    "conversation": "conversation.jsonl",
    "decision": "routing.jsonl",
    "laya": "routing.jsonl",
    "intent": "routing.jsonl",
    "router": "routing.jsonl",
    "routing": "routing.jsonl",
    "vema": "vema.jsonl",
    "test": "app.jsonl",
    "app": "app.jsonl",
}

_lock = threading.Lock()
_rate: dict[str, float] = {}
_run_id = (os.environ.get("VEGA_RUN_ID") or "").strip() or uuid.uuid4().hex[:12]
_clock: Callable[[], datetime] | None = None


def set_log_clock(clock: Callable[[], datetime] | None) -> None:
    """Tests: inject local datetimes for midnight rollover."""
    global _clock
    _clock = clock


def run_id() -> str:
    return _run_id


def _now() -> datetime:
    if _clock is not None:
        return _clock()
    return datetime.now().astimezone()


def _in_test_mode() -> bool:
    if (os.environ.get("VEGA_TEST_MODE") or "").strip().casefold() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return True
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return True
    return False


def log_dir() -> Path:
    """Root log directory (not the per-day folder)."""
    override = os.environ.get("VEGA_LOG_DIR")
    if override:
        path = Path(override)
    elif _in_test_mode():
        path = _LEGACY_DIR / "tests" / run_id()
    else:
        path = _LEGACY_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def day_dir(when: datetime | None = None) -> Path:
    stamp = (when or _now()).strftime("%Y-%m-%d")
    path = log_dir() / stamp
    path.mkdir(parents=True, exist_ok=True)
    return path


def file_for_component(component: str) -> str:
    key = (component or "app").strip().casefold()
    return _COMPONENT_FILE.get(key, "app.jsonl")


def listener_text_log_path() -> Path:
    """Native listener --log-file (text). JSON events still go through log_event."""
    return day_dir() / "listener.log"


def launcher_log_path() -> Path:
    return day_dir() / "launcher.log"


def _rotated_name(path: Path, index: int) -> Path:
    return path.with_name(path.name + f".{index}")


def rotate_file(path: Path, *, max_bytes: int | None = None, keep: int | None = None) -> None:
    """Rotate a single log file if it exceeds max_bytes. Safe to call often."""
    max_bytes = DEFAULT_MAX_BYTES if max_bytes is None else max_bytes
    keep = DEFAULT_KEEP if keep is None else keep
    try:
        if not path.is_file():
            return
        if path.stat().st_size < max_bytes:
            return
        oldest = _rotated_name(path, keep)
        if oldest.is_file():
            oldest.unlink()
        for i in range(keep - 1, 0, -1):
            src = _rotated_name(path, i)
            dst = _rotated_name(path, i + 1)
            if src.is_file():
                if dst.is_file():
                    dst.unlink()
                src.rename(dst)
        first = _rotated_name(path, 1)
        if first.is_file():
            first.unlink()
        path.rename(first)
        path.write_text("", encoding="utf-8")
    except Exception:
        pass


def _iter_log_files(directory: Path) -> list[Path]:
    out: list[Path] = []
    try:
        for p in directory.rglob("*"):
            if p.is_file():
                out.append(p)
    except Exception:
        return []
    return out


def enforce_retention(directory: Path | None = None, *, days: int | None = None) -> None:
    """Delete dated folders older than retention (never the tests/ parent itself)."""
    directory = directory or log_dir()
    days = DEFAULT_RETENTION_DAYS if days is None else days
    cutoff = (_now() - timedelta(days=max(1, days))).date()
    try:
        for child in directory.iterdir():
            if not child.is_dir():
                continue
            if child.name == "tests":
                continue
            try:
                folder_day = datetime.strptime(child.name, "%Y-%m-%d").date()
            except ValueError:
                continue
            if folder_day < cutoff:
                for p in child.rglob("*"):
                    if p.is_file():
                        try:
                            p.unlink()
                        except Exception:
                            pass
                try:
                    child.rmdir()
                except Exception:
                    pass
    except Exception:
        pass


def enforce_dir_budget(directory: Path | None = None, *, max_bytes: int | None = None) -> None:
    """Delete oldest files if the logs tree exceeds the budget."""
    directory = directory or log_dir()
    max_bytes = DEFAULT_DIR_MAX_BYTES if max_bytes is None else max_bytes
    try:
        files = _iter_log_files(directory)
        total = sum(p.stat().st_size for p in files if p.exists())
        if total <= max_bytes:
            return

        def sort_key(p: Path) -> tuple:
            name = p.name
            is_rot = 0 if re.search(r"\.\d+$", name) else 1
            try:
                mtime = p.stat().st_mtime
            except Exception:
                mtime = 0.0
            return (is_rot, mtime)

        for p in sorted(files, key=sort_key):
            if total <= max_bytes:
                break
            try:
                size = p.stat().st_size
                if p.name in {"vega.log", "vega-listener.log"} and any(
                    x.name.startswith(p.name + ".") for x in files
                ):
                    continue
                if p.name in {"vega.log", "vega-listener.log"}:
                    p.write_text("", encoding="utf-8")
                    total -= size
                    continue
                p.unlink()
                total -= size
            except Exception:
                continue
    except Exception:
        pass


# Conversational transcript fields (kept when VEGA_LOG_TRANSCRIPTS is set).
_TRANSCRIPT_FIELD_NAMES = frozenset(
    {
        "text",
        "transcript",
        "last_text",
        "user_text",
        "user_said",
        "assistant_said",
        "assistant_text",
        "answer",
        "reply",
        "speech",
        "display_text",
        "speak_text",
        "result_text",
        "output_text",
    }
)
_TRANSCRIPT_MAX_CHARS = int(os.environ.get("VEGA_LOG_TRANSCRIPT_MAX_CHARS", "4000"))


def core_diag_enabled() -> bool:
    """Development diagnostics. Production leaves VEGA_CORE_DIAG unset."""
    raw = (os.environ.get("VEGA_CORE_DIAG") or "").strip().casefold()
    return raw in {"1", "true", "yes", "on"}


def transcripts_enabled() -> bool:
    """Whether spoken/typed conversation text may appear in logs."""
    if core_diag_enabled():
        return True
    raw = (os.environ.get("VEGA_LOG_TRANSCRIPTS") or "").strip().casefold()
    return raw in {"1", "true", "yes", "on"}


def _clip_transcript(value: Any, *, limit: int | None = None) -> str:
    text = str(value if value is not None else "")
    if core_diag_enabled() and limit is None:
        return text
    cap = _TRANSCRIPT_MAX_CHARS if limit is None else max(64, int(limit))
    if len(text) <= cap:
        return text
    return text[:cap] + f"…[+{len(text) - cap} chars]"


def sanitize_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Drop secrets and bulky prompt text from a log payload copy.

    When ``VEGA_LOG_TRANSCRIPTS`` is enabled, conversational fields
    (``user_said``, ``assistant_said``, ``transcript``, …) are kept clipped.
    Tokens / passwords remain redacted.
    """
    allow_transcripts = transcripts_enabled()
    out: dict[str, Any] = {}
    for k, v in fields.items():
        lk = k.casefold()
        if lk in _TRANSCRIPT_FIELD_NAMES or k in _TRANSCRIPT_FIELD_NAMES:
            if allow_transcripts:
                out[k] = _clip_transcript(v)
            else:
                out[k + "_len"] = len(str(v if v is not None else ""))
            continue
        if any(s in lk for s in _SECRET_KEYS):
            # Keep length for known bulky text keys; redact other secret-ish keys.
            if k in {"prompt", "user_text", "text", "transcript", "last_text"}:
                out[k + "_len"] = len(str(v))
            else:
                out[k] = "[redacted]"
            continue
        out[k] = v
    return out


def log_event(
    component: str,
    event: str,
    *,
    level: str = "INFO",
    file_name: str | None = None,
    rate_limit_s: float | None = None,
    **fields: Any,
) -> None:
    """Append one JSONL event. Never raises to callers."""
    try:
        dest_name = file_for_component(component)
        key = f"{dest_name}:{component}:{event}:{level}"
        now_mono = time.monotonic()
        if rate_limit_s is not None:
            with _lock:
                last = _rate.get(key, 0.0)
                if now_mono - last < rate_limit_s:
                    return
                _rate[key] = now_mono

        when = _now()
        payload: dict[str, Any] = {
            "ts": when.isoformat(timespec="milliseconds"),
            "level": level.upper(),
            "component": component,
            "event": event,
            "pid": os.getpid(),
            "run_id": run_id(),
        }
        raw_fields = dict(fields)
        # Transcripts are handled inside sanitize_fields (clip or *_len).
        cleaned = sanitize_fields(raw_fields)
        for k, v in cleaned.items():
            if v is None:
                continue
            payload[k] = v

        # Explicit file_name only for legacy tests that still pass vega.log
        # into rotate helpers; live events use the daily component file.
        target_dir = day_dir(when)
        path = target_dir / dest_name
        if file_name and file_name not in {"vega.log", "vega-listener.log"}:
            # Allow tests/tools to force a basename inside the day dir.
            if "/" not in file_name and "\\" not in file_name:
                path = target_dir / file_name

        line = json.dumps(payload, ensure_ascii=False) + "\n"
        with _lock:
            _append_locked(path, line)
            enforce_retention()
            enforce_dir_budget()
    except Exception:
        pass


def _append_locked(path: Path, line: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    with lock_path.open("a", encoding="utf-8") as lf:
        try:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        except Exception:
            pass
        try:
            rotate_file(path)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()
        finally:
            try:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass


def log_conversation_exchange(
    *,
    user_said: str,
    assistant_said: str,
    source: str = "",
    conversation_id: str = "",
    **extra: Any,
) -> None:
    """Log one clear USER / VEGA exchange for human review.

    Writes JSONL (``conversation.jsonl``) and a plain-text mirror
    (``conversation.txt``) when transcripts are enabled. Never raises.
    """
    try:
        user = _clip_transcript(user_said)
        assistant = _clip_transcript(assistant_said)
        fields: dict[str, Any] = {
            "user_said": user,
            "assistant_said": assistant,
            "user_chars": len(str(user_said or "")),
            "assistant_chars": len(str(assistant_said or "")),
        }
        if source:
            fields["source"] = source
        if conversation_id:
            fields["conversation_id"] = conversation_id
        for k, v in extra.items():
            if v is None:
                continue
            fields[k] = v
        log_event("conversation", "conversation.exchange", level="INFO", **fields)

        if not transcripts_enabled():
            return
        when = _now()
        stamp = when.strftime("%H:%M:%S")
        lines = [
            f"[{stamp}] USER: {user}",
            f"[{stamp}] VEGA: {assistant}",
            "",
        ]
        path = day_dir(when) / "conversation.txt"
        with _lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write('\n'.join(lines))
                fh.flush()
    except Exception:
        pass



_CONVERSATION_LABELS = {
    "ambient": "AMBIENT",
    "stt_final": "STT",
    "typed": "TYPED",
    "wake": "WAKE",
    "request": "REQUEST",
    "laya": "LAYA",
    "speech": "VEGA speech",
    "display": "VEGA display",
    "silent": "SILENT",
    "rejected": "REJECTED",
    "failed": "FAILED",
    "canceled": "CANCELED",
}


def log_conversation_event(kind: str, text: str = "", **fields: Any) -> None:
    """Append one chronological conversation event. Never raises.

    Ambient lines stay distinct from direct requests. When development
    diagnostics are on, text is stored in full.
    """
    try:
        if not transcripts_enabled() and not core_diag_enabled():
            return
        kind_key = (kind or "event").strip().casefold()
        body = _clip_transcript(text)
        payload: dict[str, Any] = {
            "kind": kind_key,
            "text": body,
            "chars": len(str(text or "")),
        }
        for k, v in fields.items():
            if v is None:
                continue
            payload[k] = v
        log_event("conversation", "conversation.event", level="INFO", **payload)

        when = _now()
        stamp = when.strftime("%H:%M:%S")
        label = _CONVERSATION_LABELS.get(kind_key, kind_key.upper())
        source = str(fields.get("source") or "").strip()
        engine = str(fields.get("engine") or "").strip()
        meta = "/".join(x for x in (source, engine) if x)
        prefix = f"[{stamp}] {label}"
        if meta:
            prefix += f" ({meta})"
        if kind_key == "silent" and not body:
            line = f"{prefix}: (silent)\n"
        elif kind_key == "wake":
            wake = str(fields.get("wake") or "").strip()
            command = str(fields.get("command") or body).strip()
            line = f"{prefix}: {wake} -> {command}\n" if wake else f"{prefix}: {command}\n"
        else:
            line = f"{prefix}: {body}\n"
        path = day_dir(when) / "conversation.txt"

        def _append() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()

        if _in_test_mode():
            with _lock:
                _append()
        else:
            try:
                from context.core_run_diag import append_text

                append_text(path, line)
            except Exception:
                with _lock:
                    _append()
    except Exception:
        pass
