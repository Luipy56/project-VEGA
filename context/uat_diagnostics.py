"""Opt-in local UAT diagnostics (Phase 2A.1). Disabled by default.

Enable with VEGA_UAT_DIAG=1. Writes JSONL under the active log day dir.
Never logs credentials or authorization headers. No extra inference calls.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

_lock = threading.Lock()
_enabled_cache: bool | None = None


def uat_diag_enabled() -> bool:
    global _enabled_cache
    if _enabled_cache is not None:
        return _enabled_cache
    raw = (os.environ.get("VEGA_UAT_DIAG") or "").strip().casefold()
    _enabled_cache = raw in {"1", "true", "yes", "on"}
    return _enabled_cache


def reset_uat_diag_cache_for_tests() -> None:
    global _enabled_cache
    _enabled_cache = None


def _out_path() -> Path | None:
    try:
        from listen.logging_util import day_dir

        d = Path(day_dir())
        d.mkdir(parents=True, exist_ok=True)
        return d / "uat_diagnostics.jsonl"
    except Exception:
        return None


def _safe(obj: Any) -> Any:
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            key = str(k)
            if any(
                s in key.casefold()
                for s in ("authorization", "api_key", "token", "password", "secret")
            ):
                out[key] = "[redacted]"
            else:
                out[key] = _safe(v)
        return out
    if isinstance(obj, (list, tuple)):
        return [_safe(x) for x in obj]
    return str(obj)[:4000]


def record_uat_diag(event: str, **payload: Any) -> None:
    if not uat_diag_enabled():
        return
    path = _out_path()
    if path is None:
        return
    row = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "event": event,
        **{k: _safe(v) for k, v in payload.items()},
    }
    line = json.dumps(row, ensure_ascii=False, default=str) + "\n"
    with _lock:
        try:
            with path.open("a", encoding="utf-8") as fh:
                fh.write(line)
        except Exception:
            pass


def hash_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def summarize_messages(messages: list[Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for msg in list(messages or []):
        kind = type(msg).__name__
        parts_out: list[dict[str, Any]] = []
        for part in list(getattr(msg, "parts", []) or []):
            pname = type(part).__name__
            content = getattr(part, "content", None)
            if isinstance(content, str):
                parts_out.append(
                    {
                        "part": pname,
                        "chars": len(content),
                        "sha16": hash_text(content),
                        "preview": content[:240],
                        "has_ambient": "AMBIENT_CONTEXT" in content,
                        "has_host_mac": "HOST_MAC_TELEMETRY" in content,
                    }
                )
            else:
                parts_out.append({"part": pname, "repr": str(part)[:240]})
        out.append({"kind": kind, "parts": parts_out})
    return out
