"""VEMA MaestroClient protocol + in-process StubMaestroClient (Phase 2C).

Default transport is stub: no network I/O. Live Maestro transports will share
this interface later. Model choice and remote endpoints stay out of scope here.
"""

from __future__ import annotations

import json
import logging
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Protocol, runtime_checkable

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCHEMA_PATH = ROOT / "context" / "vema_schema.json"
VEMA_VERSION = "0.1"
DEFAULT_TRANSPORT = "stub"

_STATUS_QUEUED = "queued"
_STATUS_UNKNOWN = "unknown"


@dataclass(frozen=True)
class VemaConfig:
    """VEMA / Maestro handoff settings (config.toml [vema])."""

    enabled: bool = False
    transport: str = DEFAULT_TRANSPORT
    dry_run: bool = False
    ollama_model: str = ""

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any] | None) -> VemaConfig:
        data = dict(raw or {})
        transport = str(data.get("transport") or DEFAULT_TRANSPORT).strip().casefold()
        if not transport:
            transport = DEFAULT_TRANSPORT
        model = str(data.get("ollama_model") or "").strip()
        return cls(
            enabled=bool(data.get("enabled", False)),
            transport=transport,
            dry_run=bool(data.get("dry_run", False)),
            ollama_model=model,
        )


class MaestroClientError(ValueError):
    """Invalid VEMA payload or stub client misuse."""


@runtime_checkable
class MaestroClient(Protocol):
    """Stable interface for VEGA → Maestro handoff (stub or live)."""

    def create_task(self, payload: Mapping[str, Any]) -> str:
        """Accept task.create payload (or full envelope); return Maestro task id."""

    def get_status(self, task_id: str) -> dict[str, Any]:
        """Return status dict for a previously created task id."""

    def ping(self) -> bool:
        """Health probe; stub always returns True."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_schema(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def _payload_validator(schema: dict[str, Any]):
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:  # pragma: no cover - env misconfig
        raise MaestroClientError(
            "jsonschema is required for StubMaestroClient; "
            "install with: pip install 'jsonschema>=4.20'"
        ) from exc
    payload_schema = {
        "$schema": schema.get("$schema"),
        "$defs": schema.get("$defs") or {},
        "$ref": "#/$defs/task_create_payload",
    }
    Draft202012Validator.check_schema(payload_schema)
    return Draft202012Validator(payload_schema)


def _envelope_validator(schema: dict[str, Any]):
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:  # pragma: no cover
        raise MaestroClientError(
            "jsonschema is required for StubMaestroClient; "
            "install with: pip install 'jsonschema>=4.20'"
        ) from exc
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _looks_like_envelope(obj: Mapping[str, Any]) -> bool:
    return "vema" in obj and "kind" in obj and "payload" in obj


def _safe_log_fields(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Log metadata only — never prompt / context / auth secrets."""
    title = str(payload.get("title") or "")
    prompt = str(payload.get("prompt") or "")
    excerpt = payload.get("context_excerpt")
    return {
        "title_len": len(title),
        "prompt_len": len(prompt),
        "has_context_excerpt": bool(excerpt),
        "priority": payload.get("priority"),
        "dry_run": payload.get("dry_run"),
        "locale": payload.get("locale"),
    }


class StubMaestroClient:
    """In-process Maestro stand-in: schema validate + RAM store; no network."""

    def __init__(
        self,
        *,
        schema_path: Path | None = None,
        config: VemaConfig | None = None,
    ) -> None:
        self._schema_path = schema_path or DEFAULT_SCHEMA_PATH
        self.config = config or VemaConfig()
        if self.config.transport != DEFAULT_TRANSPORT:
            raise MaestroClientError(
                f"StubMaestroClient only supports transport={DEFAULT_TRANSPORT!r}, "
                f"got {self.config.transport!r}"
            )
        schema = _load_schema(self._schema_path)
        self._payload_validator = _payload_validator(schema)
        self._envelope_validator = _envelope_validator(schema)
        self._lock = threading.Lock()
        self._tasks: dict[str, dict[str, Any]] = {}

    def create_task(self, payload: Mapping[str, Any]) -> str:
        if not isinstance(payload, Mapping):
            raise MaestroClientError("create_task expects a mapping")
        data = dict(payload)
        if _looks_like_envelope(data):
            errors = sorted(
                self._envelope_validator.iter_errors(data), key=lambda e: list(e.path)
            )
            if errors:
                raise MaestroClientError(
                    "invalid VEMA envelope: " + "; ".join(e.message for e in errors)
                )
            if data.get("kind") != "task.create":
                raise MaestroClientError(
                    f"create_task requires kind=task.create, got {data.get('kind')!r}"
                )
            body = dict(data.get("payload") or {})
            message_id = str(data.get("id") or "")
        else:
            errors = sorted(
                self._payload_validator.iter_errors(data), key=lambda e: list(e.path)
            )
            if errors:
                raise MaestroClientError(
                    "invalid task.create payload: "
                    + "; ".join(e.message for e in errors)
                )
            body = data
            message_id = ""

        task_id = f"stub-{uuid.uuid4().hex[:12]}"
        record = {
            "id": task_id,
            "status": _STATUS_QUEUED,
            "created_at": _utc_now_iso(),
            "message_id": message_id or None,
            "title": str(body.get("title") or ""),
            "payload": body,
            "transport": DEFAULT_TRANSPORT,
        }
        with self._lock:
            self._tasks[task_id] = record
        logger.info(
            "StubMaestroClient.create_task id=%s fields=%s",
            task_id,
            _safe_log_fields(body),
        )
        return task_id

    def get_status(self, task_id: str) -> dict[str, Any]:
        tid = str(task_id or "").strip()
        if not tid:
            raise MaestroClientError("task_id is empty")
        with self._lock:
            record = self._tasks.get(tid)
        if record is None:
            return {
                "id": tid,
                "status": _STATUS_UNKNOWN,
                "transport": DEFAULT_TRANSPORT,
                "ok": False,
            }
        return {
            "id": record["id"],
            "status": record["status"],
            "created_at": record["created_at"],
            "title": record["title"],
            "transport": DEFAULT_TRANSPORT,
            "ok": True,
        }

    def ping(self) -> bool:
        logger.info("StubMaestroClient.ping ok=true transport=stub")
        return True


def maestro_client_from_mapping(
    raw: Mapping[str, Any] | None,
    *,
    schema_path: Path | None = None,
) -> MaestroClient:
    """Factory: currently only stub transport; rejects unknown transports."""
    cfg = VemaConfig.from_mapping(raw)
    if cfg.transport != DEFAULT_TRANSPORT:
        raise MaestroClientError(
            f"unsupported VEMA transport {cfg.transport!r} "
            f"(only {DEFAULT_TRANSPORT!r} is implemented)"
        )
    return StubMaestroClient(schema_path=schema_path, config=cfg)
