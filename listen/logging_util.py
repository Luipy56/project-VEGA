"""Structured JSON Lines logging for project-VEGA."""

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

_lock = threading.Lock()
_rate: dict[str, float] = {}


def log_dir() -> Path:
    path = DEFAULT_LOG_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def _rotate(path: Path, max_bytes: int = 2_000_000, keep: int = 3) -> None:
    try:
        if not path.is_file() or path.stat().st_size < max_bytes:
            return
        for i in range(keep, 0, -1):
            src = path if i == 1 else path.with_suffix(path.suffix + f".{i-1}")
            dst = path.with_suffix(path.suffix + f".{i}")
            if src.is_file():
                if dst.is_file():
                    dst.unlink()
                src.rename(dst)
        path.write_text("", encoding="utf-8")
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
            _rotate(path)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:
        pass
