"""Structured JSON Lines logging for project-VEGA (size-capped + rotated)."""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOG_DIR = Path(os.environ.get("VEGA_LOG_DIR", str(ROOT / "logs")))

# Defaults keep Always Listening from filling the disk.
# Override: VEGA_LOG_MAX_BYTES, VEGA_LOG_KEEP, VEGA_LOG_DIR_MAX_BYTES
DEFAULT_MAX_BYTES = int(os.environ.get("VEGA_LOG_MAX_BYTES", str(2 * 1024 * 1024)))  # 2 MiB / file
DEFAULT_KEEP = int(os.environ.get("VEGA_LOG_KEEP", "3"))  # active + .1 .. .N
DEFAULT_DIR_MAX_BYTES = int(os.environ.get("VEGA_LOG_DIR_MAX_BYTES", str(20 * 1024 * 1024)))  # 20 MiB total

_lock = threading.Lock()
_rate: dict[str, float] = {}


def log_dir() -> Path:
    path = DEFAULT_LOG_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def _rotated_name(path: Path, index: int) -> Path:
    # vega.log -> vega.log.1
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
        # Delete oldest first.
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
        # Move current → .1 and start a fresh file.
        first = _rotated_name(path, 1)
        if first.is_file():
            first.unlink()
        path.rename(first)
        path.write_text("", encoding="utf-8")
    except Exception:
        pass


def enforce_dir_budget(directory: Path | None = None, *, max_bytes: int | None = None) -> None:
    """Delete oldest rotated/log files if the logs directory exceeds the budget."""
    directory = directory or log_dir()
    max_bytes = DEFAULT_DIR_MAX_BYTES if max_bytes is None else max_bytes
    try:
        files = [p for p in directory.iterdir() if p.is_file()]
        total = sum(p.stat().st_size for p in files)
        if total <= max_bytes:
            return
        # Prefer deleting numbered rotations and older mtimes first.
        def sort_key(p: Path) -> tuple:
            name = p.name
            # rotations like foo.log.2 sort before active foo.log when pruning
            is_rot = 0 if name.rsplit(".", 1)[-1].isdigit() else 1
            return (is_rot, p.stat().st_mtime)

        for p in sorted(files, key=sort_key):
            if total <= max_bytes:
                break
            # Never delete the active primary files until rotations are gone,
            # unless still over budget (then truncate active).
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


def log_event(
    component: str,
    event: str,
    *,
    level: str = "INFO",
    file_name: str = "vega.log",
    rate_limit_s: float | None = None,
    **fields: Any,
) -> None:
    """Append one JSONL event. Never raises to callers."""
    try:
        key = f"{file_name}:{component}:{event}:{level}"
        now = time.monotonic()
        if rate_limit_s is not None:
            with _lock:
                last = _rate.get(key, 0.0)
                if now - last < rate_limit_s:
                    return
                _rate[key] = now

        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).astimezone().isoformat(timespec="milliseconds"),
            "level": level.upper(),
            "component": component,
            "event": event,
            "pid": os.getpid(),
        }
        for k, v in fields.items():
            if v is None:
                continue
            # Privacy: never store full transcripts unless explicitly allowed.
            if k in {"text", "transcript", "last_text"} and not os.environ.get("VEGA_LOG_TRANSCRIPTS"):
                payload[k + "_len"] = len(str(v))
                continue
            payload[k] = v

        path = log_dir() / file_name
        with _lock:
            rotate_file(path)
            enforce_dir_budget()
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:
        pass
