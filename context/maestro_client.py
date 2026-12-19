"""VEMA MaestroClient protocol + in-process StubMaestroClient (Phase 2C).

Default transport is stub: no network I/O. Live Maestro transports will share
this interface later. Model choice and remote endpoints stay out of scope here.
"""

from __future__ import annotations

from context.vema_egress import (
    VemaEgressBlocked,
    assert_live_vema_allowed,
    force_stub_transport_in_tests,
)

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
    base_url: str = "http://127.0.0.1:18765"
    token: str = ""
    # Prep for Maestro Smart Session Resolver (VEGA client only; default off).
    smart_session_client: bool = False
    # 0.0.128: confirmed SessionBindingStore + ignore model session_ref/force_create.
    # Default off until confirmation gates are accepted.
    safe_session_continuity: bool = False

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any] | None) -> VemaConfig:
        data = dict(raw or {})
        transport = str(data.get("transport") or DEFAULT_TRANSPORT).strip().casefold()
        if not transport:
            transport = DEFAULT_TRANSPORT
        model = str(data.get("ollama_model") or "").strip()
        base_url = str(
            data.get("base_url")
            or data.get("http_base_url")
            or "http://127.0.0.1:18765"
        ).strip()
        token = str(data.get("token") or data.get("http_token") or "").strip()
        if not token:
            import os
            token = (os.environ.get("VEMA_HTTP_TOKEN") or "").strip()
        return cls(
            enabled=bool(data.get("enabled", False)),
            transport=transport,
            dry_run=bool(data.get("dry_run", False)),
            ollama_model=model,
            base_url=base_url,
            token=token,
            smart_session_client=bool(data.get("smart_session_client", False)),
            safe_session_continuity=bool(
                data.get("safe_session_continuity", False)
            ),
        )


class MaestroClientError(ValueError):
    """Invalid VEMA payload or stub client misuse."""


@runtime_checkable
class MaestroClient(Protocol):
    """Stable interface for VEGA → Maestro handoff (stub or live)."""

    def work(
        self,
        *,
        prompt: str,
        client_request_id: str = "",
        hints: Mapping[str, Any] | None = None,
        session_ref: str = "",
        filters: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Semantic Maestro work (no prefer=create unless caller sets it)."""


    def request_status(self, *, request_id: str = "", client_request_id: str = "") -> dict[str, Any]:
        """Poll Maestro ledger by server request_id or client_request_id."""
        rid = (request_id or client_request_id or "").strip()
        if not rid:
            raise MaestroClientError("request_status requires request_id or client_request_id")
        filters: dict[str, Any] = {}
        if (request_id or "").strip():
            filters["request_id"] = request_id.strip()
        return self.query(
            op="request_status",
            filters=filters,
            client_request_id=(client_request_id or rid).strip(),
        )

    def create_task(self, payload: Mapping[str, Any]) -> str:
        """Explicit force-create only (HTTP may inject hints.prefer=create)."""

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

    def work(
        self,
        *,
        prompt: str,
        client_request_id: str = "",
        hints: Mapping[str, Any] | None = None,
        session_ref: str = "",
        filters: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """In-process semantic work stand-in (no network; no prefer injection)."""
        rid = str(client_request_id or "").strip() or uuid.uuid4().hex
        ref = str(session_ref or "").strip()
        hints_out = dict(hints or {})
        prefer = str(hints_out.get("prefer") or "").strip().casefold()
        if prefer == "create":
            action, state, message = "create", "queued", "stub force-create accepted"
        else:
            action, state, message = "resume", "running", "stub semantic work accepted"
        if not ref:
            ref = f"vs_stub{uuid.uuid4().hex[:16]}"
        payload = {
            "prompt": prompt,
            "hints": hints_out,
            "session_ref": ref,
            "filters": dict(filters or {}),
            "client_request_id": rid,
            "dry_run": bool(self.config.dry_run),
        }
        excerpt = hints_out.get("context_excerpt")
        if excerpt:
            payload["context_excerpt"] = excerpt
        record = {
            "id": rid,
            "status": _STATUS_QUEUED,
            "created_at": _utc_now_iso(),
            "message_id": None,
            "title": (prompt or "")[:80],
            "payload": payload,
            "transport": DEFAULT_TRANSPORT,
            "work_response": True,
        }
        with self._lock:
            self._tasks[rid] = record
        logger.info(
            "StubMaestroClient.work id=%s prefer=%s session_ref=%s",
            rid,
            prefer or "-",
            ref[:24],
        )
        return {
            "ok": True,
            "action": action,
            "state": state,
            "request_id": rid,
            "session_ref": ref,
            "message": message,
            "data": {"session_ref": ref, "thread_id": None},
        }

    def request_status(self, *, request_id: str = "", client_request_id: str = "") -> dict[str, Any]:
        """Protocol method: poll stub ledger by request id / client_request_id."""
        rid = (request_id or client_request_id or "").strip()
        if not rid:
            raise MaestroClientError(
                "request_status requires request_id or client_request_id"
            )
        with self._lock:
            record = self._tasks.get(rid)
        if record is None:
            return {
                "ok": False,
                "state": "status_unavailable",
                "request_id": rid,
                "data": {"request": {"request_id": rid, "session_ref": ""}},
            }
        payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
        state = str(record.get("status") or "")
        work_state = {
            _STATUS_QUEUED: "running",
            _STATUS_UNKNOWN: "status_unavailable",
        }.get(state, state or "status_unavailable")
        return {
            "ok": True,
            "state": work_state,
            "request_id": rid,
            "data": {
                "request": {
                    "request_id": rid,
                    "session_ref": str(payload.get("session_ref") or ""),
                }
            },
        }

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



class HttpMaestroClient:
    """Live VEGA → Maestro Request Gateway over loopback HTTP (via SSH LocalForward)."""

    def __init__(self, *, config: VemaConfig, timeout_s: float = 45.0) -> None:
        self.config = config
        self.timeout_s = float(timeout_s)
        base = (config.base_url or "").strip().rstrip("/")
        if not base:
            raise MaestroClientError("http transport requires base_url")
        if not base.startswith("http://127.0.0.1") and not base.startswith(
            "http://localhost"
        ):
            raise MaestroClientError(
                f"VEMA http base_url must be loopback, got {base!r}"
            )
        if not (config.token or "").strip():
            raise MaestroClientError("http transport requires token")
        self.base_url = base
        self._token = config.token.strip()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        import urllib.error
        import urllib.request

        try:
            assert_live_vema_allowed(path=path, source="HttpMaestroClient")
        except VemaEgressBlocked as exc:
            raise MaestroClientError(str(exc)) from exc

        url = f"{self.base_url}{path}"
        data = None
        headers = self._headers()
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except TimeoutError as exc:
            raise MaestroClientError(
                f"Maestro HTTP timeout after {self.timeout_s:.0f}s at {url}: timed out"
            ) from exc
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise MaestroClientError(
                f"Maestro HTTP {exc.code}: {detail or exc.reason}"
            ) from exc
        except urllib.error.URLError as exc:
            if "timed out" in str(exc).casefold():
                raise MaestroClientError(
                    f"Maestro HTTP timeout after {self.timeout_s:.0f}s at {url}: timed out"
                ) from exc
            raise MaestroClientError(f"Maestro unreachable at {url}: {exc}") from exc
        try:
            obj = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError as exc:
            raise MaestroClientError("Maestro returned non-JSON") from exc
        if not isinstance(obj, dict):
            raise MaestroClientError("Maestro returned non-object JSON")
        return obj

    def ping(self) -> bool:
        try:
            obj = self._request("GET", "/vema/v1/health")
            return bool(obj.get("ok"))
        except MaestroClientError:
            logger.info("HttpMaestroClient.ping failed", exc_info=True)
            return False

    def query(self, *, op: str, **extra: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {"kind": "query", "op": op}
        payload.update(extra)
        return self._request("POST", "/vema/v1/query", body=payload)

    def work(
        self,
        *,
        prompt: str,
        client_request_id: str = "",
        hints: Mapping[str, Any] | None = None,
        session_ref: str = "",
        filters: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """POST /vema/v1/work (Maestro v0.6.35+ contract).

        0.0.130: requires AuthorizedMaestroEgress token. No unsafe bypass flag.
        """
        from context.vema_authorized_egress import assert_work_authorized

        assert_work_authorized(source="HttpMaestroClient.work")
        body: dict[str, Any] = {
            "kind": "work",
            "prompt": prompt if prompt is not None else "",
        }
        if client_request_id:
            body["client_request_id"] = client_request_id
        ref = (session_ref or "").strip()
        if ref:
            body["session_ref"] = ref
        hints_out: dict[str, Any] = dict(hints or {})
        if ref:
            hints_out.setdefault("session_ref", ref)
        # Drop empty prefer so we never accidentally hard-gate the resolver.
        if not str(hints_out.get("prefer") or "").strip():
            hints_out.pop("prefer", None)
        if hints_out:
            body["hints"] = hints_out
        if filters:
            filt = {k: v for k, v in dict(filters).items() if v not in (None, "")}
            if filt:
                body["filters"] = filt
        return self._request("POST", "/vema/v1/work", body=body)

    def create_task(self, payload: Mapping[str, Any]) -> str:
        """Explicit force-create → Maestro work with hints.prefer=create.

        0.0.130: requires AuthorizedMaestroEgress token. No unsafe bypass flag.
        """
        from context.vema_authorized_egress import assert_work_authorized

        assert_work_authorized(source="HttpMaestroClient.create_task")
        if _looks_like_envelope(payload):
            inner = payload.get("payload") if isinstance(payload.get("payload"), dict) else {}
            title = str(inner.get("title") or "")
            prompt = str(inner.get("prompt") or title or "").strip()
        else:
            prompt = str(payload.get("prompt") or payload.get("title") or "").strip()
        if not prompt:
            raise MaestroClientError("create_task missing prompt")
        resp = self.work(prompt=prompt, hints={"prefer": "create"})
        rid = str(resp.get("request_id") or resp.get("data", {}).get("request_id") or "")
        if not rid:
            rid = uuid.uuid4().hex[:12]
        logger.info("HttpMaestroClient.create_task request_id=%s ok=%s", rid, resp.get("ok"))
        return rid

    def get_status(self, task_id: str) -> dict[str, Any]:
        try:
            return self.query(
                op="request_status",
                filters={"request_id": task_id},
                client_request_id=task_id,
            )
        except MaestroClientError as exc:
            return {"id": task_id, "status": _STATUS_UNKNOWN, "error": str(exc)}


def maestro_client_from_mapping(
    raw: Mapping[str, Any] | None,
    *,
    schema_path: Path | None = None,
) -> MaestroClient:
    """Factory: stub (in-process) or http (Maestro Request Gateway)."""
    cfg = VemaConfig.from_mapping(raw)
    transport = (cfg.transport or DEFAULT_TRANSPORT).casefold()
    # Fail closed: automated tests never get a live client unless opted in.
    if force_stub_transport_in_tests() and transport in {"http", "live", "gateway"}:
        stub_cfg = VemaConfig.from_mapping(
            {**(dict(raw or {})), "transport": DEFAULT_TRANSPORT}
        )
        return StubMaestroClient(schema_path=schema_path, config=stub_cfg)
    if transport in {DEFAULT_TRANSPORT, "none", "off", ""}:
        return StubMaestroClient(schema_path=schema_path, config=cfg)
    if transport in {"http", "live", "gateway"}:
        return HttpMaestroClient(config=cfg)
    raise MaestroClientError(
        f"unsupported VEMA transport {cfg.transport!r} "
        f"(supported: stub, http)"
    )
