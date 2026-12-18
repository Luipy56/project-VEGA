"""Run-scoped VEGA Core diagnostics.

Extends the existing ``VEGA_CORE_DIAG`` path. Disabled unless that flag is
set. Writes stay local. Secret keys are redacted. Prompt and model text are
kept in full when diagnostics are enabled. Disk writes run on a background
thread so inference and audio are not blocked.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_SECRET_MARKERS = (
    "authorization",
    "api_key",
    "apikey",
    "token",
    "password",
    "secret",
    "credential",
)

_lock = threading.RLock()
_io_q: queue.Queue[tuple[str, Any] | None] | None = None
_io_thread: threading.Thread | None = None
_turn_index = 0
_snapshots_written = False
_git_commit: str | None = None


def core_diag_enabled() -> bool:
    return (os.environ.get("VEGA_CORE_DIAG") or "").strip().casefold() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _sync_writes() -> bool:
    if (os.environ.get("VEGA_TEST_MODE") or "").strip().casefold() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return True
    return bool(os.environ.get("PYTEST_CURRENT_TEST"))


def log_root() -> Path:
    raw = (os.environ.get("VEGA_LOG_DIR") or "").strip()
    if raw:
        path = Path(raw)
    else:
        path = _ROOT / "logs" / "vega-core-experimental"
    path.mkdir(parents=True, exist_ok=True)
    return path


def diag_dir() -> Path:
    out = log_root() / "core_diag"
    out.mkdir(parents=True, exist_ok=True)
    return out


def run_id() -> str:
    try:
        from listen.logging_util import run_id as _rid

        return _rid()
    except Exception:
        return (os.environ.get("VEGA_RUN_ID") or "").strip() or "unknown"


def git_commit() -> str:
    global _git_commit
    if _git_commit is not None:
        return _git_commit
    try:
        _git_commit = subprocess.check_output(
            ["git", "-C", str(_ROOT), "rev-parse", "--short", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        _git_commit = "unknown"
    return _git_commit


def next_turn_index() -> int:
    global _turn_index
    with _lock:
        _turn_index += 1
        return _turn_index


def reset_for_tests() -> None:
    global _turn_index, _snapshots_written, _git_commit
    flush(timeout_s=2.0)
    with _lock:
        _turn_index = 0
        _snapshots_written = False
        _git_commit = None


def redact(obj: Any) -> Any:
    """Copy a payload and redact secret-looking keys. Keep prompt text."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            key = str(k)
            lk = key.casefold()
            if any(s in lk for s in _SECRET_MARKERS):
                out[key] = "[redacted]"
            else:
                out[key] = redact(v)
        return out
    if isinstance(obj, (list, tuple)):
        return [redact(x) for x in obj]
    return obj


def _ensure_worker() -> None:
    global _io_q, _io_thread
    with _lock:
        if _io_thread is not None and _io_thread.is_alive():
            return
        _io_q = queue.Queue()

        def _run() -> None:
            assert _io_q is not None
            while True:
                item = _io_q.get()
                try:
                    if item is None:
                        return
                    kind, payload = item
                    if kind == "text":
                        path, text = payload
                        Path(path).parent.mkdir(parents=True, exist_ok=True)
                        Path(path).write_text(text, encoding="utf-8")
                    elif kind == "append":
                        path, text = payload
                        Path(path).parent.mkdir(parents=True, exist_ok=True)
                        with Path(path).open("a", encoding="utf-8") as fh:
                            fh.write(text)
                            fh.flush()
                except Exception:
                    pass
                finally:
                    _io_q.task_done()

        _io_thread = threading.Thread(
            target=_run, name="vega-core-diag-io", daemon=True
        )
        _io_thread.start()


def _submit(kind: str, payload: Any) -> None:
    if _sync_writes():
        path, text = payload
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        if kind == "text":
            Path(path).write_text(text, encoding="utf-8")
        else:
            with Path(path).open("a", encoding="utf-8") as fh:
                fh.write(text)
        return
    _ensure_worker()
    assert _io_q is not None
    _io_q.put((kind, payload))


def flush(*, timeout_s: float = 5.0) -> None:
    q = _io_q
    if q is None:
        return
    deadline = time.time() + max(0.1, timeout_s)
    while time.time() < deadline:
        if q.unfinished_tasks == 0:
            return
        time.sleep(0.01)


def write_text(path: Path, text: str) -> None:
    _submit("text", (str(path), text))


def append_text(path: Path, text: str) -> None:
    _submit("append", (str(path), text))


def write_json(path: Path, payload: Any) -> None:
    write_text(path, json.dumps(redact(payload), indent=2, ensure_ascii=False) + "\n")


def ensure_snapshots(
    *,
    system_prompt: str,
    schema: dict[str, Any],
    schema_only: dict[str, Any],
    inference_options: dict[str, Any] | None = None,
) -> None:
    """Store immutable prompt/schema snapshots once per process run."""
    global _snapshots_written
    if not core_diag_enabled():
        return
    with _lock:
        if _snapshots_written:
            return
        _snapshots_written = True
    d = diag_dir()
    write_text(d / "system_prompt.txt", system_prompt or "")
    write_json(d / "schema.json", schema)
    write_json(d / "schema_response_only.json", schema_only)
    manifest = {
        "run_id": run_id(),
        "git_commit": git_commit(),
        "backend": os.environ.get("VEGA_AGENT_BACKEND") or "",
        "launcher": os.environ.get("VEGA_LAUNCHER_NAME") or "",
        "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "inference_options": inference_options or {},
        "system_prompt_file": "system_prompt.txt",
        "schema_file": "schema.json",
        "schema_response_only_file": "schema_response_only.json",
    }
    write_json(d / "run_manifest.json", manifest)
    write_json(log_root() / "run_manifest.json", manifest)


def _ns_to_s(value: Any) -> float | None:
    if value is None:
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    if n < 0:
        return None
    # Ollama reports durations in nanoseconds.
    if n > 1e6:
        return n / 1e9
    return n


def performance_from_usage(
    usage: dict[str, Any] | None,
    *,
    num_ctx: int | None = None,
    estimated_tokens: int | None = None,
) -> dict[str, Any]:
    """Derive rates only from provider-reported numbers. Never invent counts."""
    out: dict[str, Any] = {}
    if not isinstance(usage, dict):
        return out
    for key in (
        "prompt_eval_count",
        "eval_count",
        "prompt_eval_duration",
        "eval_duration",
        "load_duration",
        "total_duration",
    ):
        if key in usage and usage.get(key) is not None:
            out[key] = usage.get(key)
    prompt_n = usage.get("prompt_eval_count")
    eval_n = usage.get("eval_count")
    prompt_s = _ns_to_s(usage.get("prompt_eval_duration"))
    eval_s = _ns_to_s(usage.get("eval_duration"))
    if isinstance(prompt_n, (int, float)) and prompt_s and prompt_s > 0:
        out["prompt_tok_per_s"] = round(float(prompt_n) / prompt_s, 3)
    if isinstance(eval_n, (int, float)) and eval_s and eval_s > 0:
        out["eval_tok_per_s"] = round(float(eval_n) / eval_s, 3)
    if isinstance(prompt_n, (int, float)) and num_ctx:
        out["context_utilization"] = round(float(prompt_n) / float(num_ctx), 6)
        out["num_ctx"] = int(num_ctx)
    if estimated_tokens is not None:
        out["estimated_tokens"] = estimated_tokens
    if isinstance(prompt_n, (int, float)):
        out["measured_prompt_tokens"] = prompt_n
    return out


def write_turn(payload: dict[str, Any]) -> Path | None:
    if not core_diag_enabled():
        return None
    turn_id = str(payload.get("turn_id") or "turn")
    path = diag_dir() / f"turn-{turn_id}.json"
    body = dict(payload)
    body.setdefault("run_id", run_id())
    body.setdefault("git_commit", git_commit())
    write_json(path, body)
    return path
