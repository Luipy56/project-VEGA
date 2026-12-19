"""Persistent user-confirmed Maestro session bindings (VEGA 0.0.128).

Confirmed bindings are the only VEGA-side authority for resume routing.
The RAM MRU cache (vema_session_cache) remains for prompt hints only and is
never treated as a confirmed binding.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_BINDINGS_PATH = Path.home() / ".vega" / "maestro_session_bindings.json"


@dataclass
class SessionBinding:
    """One user-confirmed Maestro destination."""

    session_ref: str
    project_id: str = ""
    label: str = ""
    thread_title: str = ""
    confirmed_at: float = 0.0
    last_validated_at: float = 0.0
    last_client_request_id: str = ""
    mode: str = "resume"  # resume | create (create only after explicit confirm)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> SessionBinding | None:
        data = dict(raw or {})
        ref = str(data.get("session_ref") or "").strip()
        if not ref:
            return None
        return cls(
            session_ref=ref,
            project_id=str(data.get("project_id") or "").strip(),
            label=str(data.get("label") or "").strip(),
            thread_title=str(data.get("thread_title") or "").strip(),
            confirmed_at=float(data.get("confirmed_at") or 0.0),
            last_validated_at=float(data.get("last_validated_at") or 0.0),
            last_client_request_id=str(data.get("last_client_request_id") or "").strip(),
            mode=str(data.get("mode") or "resume").strip() or "resume",
        )


@dataclass
class PendingConfirmation:
    """Side-effect-free resolve result awaiting explicit user confirmation."""

    candidates: list[dict[str, Any]] = field(default_factory=list)
    prompt: str = ""
    original_user_text: str = ""
    propose_create: bool = False
    created_at: float = 0.0
    resolve_request_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> PendingConfirmation | None:
        data = dict(raw or {})
        if not data:
            return None
        cands = data.get("candidates") or []
        if not isinstance(cands, list):
            cands = []
        return cls(
            candidates=[dict(c) for c in cands if isinstance(c, dict)],
            prompt=str(data.get("prompt") or ""),
            original_user_text=str(data.get("original_user_text") or ""),
            propose_create=bool(data.get("propose_create")),
            created_at=float(data.get("created_at") or 0.0),
            resolve_request_id=str(data.get("resolve_request_id") or "").strip(),
        )


class SessionBindingStore:
    """Disk-backed confirmed binding + ephemeral pending confirmation."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = Path(path) if path is not None else DEFAULT_BINDINGS_PATH
        self._lock = threading.RLock()
        self._active: SessionBinding | None = None
        self._history: list[SessionBinding] = []
        self._pending: PendingConfirmation | None = None
        self._load()

    @property
    def path(self) -> Path:
        return self._path

    def clear(self) -> None:
        with self._lock:
            self._active = None
            self._history = []
            self._pending = None
            self._save_unlocked()

    def invalidate(self, reason: str = "") -> None:
        """Drop the active binding (failed validation / closed session)."""
        del reason  # reserved for logging callers
        with self._lock:
            self._active = None
            self._pending = None
            self._save_unlocked()

    def get_active(self) -> SessionBinding | None:
        with self._lock:
            return self._active

    def get_pending(self) -> PendingConfirmation | None:
        with self._lock:
            return self._pending

    def set_pending(self, pending: PendingConfirmation) -> None:
        with self._lock:
            if pending.created_at <= 0:
                pending.created_at = time.time()
            self._pending = pending
            self._save_unlocked()

    def clear_pending(self) -> None:
        with self._lock:
            self._pending = None
            self._save_unlocked()

    def confirm(
        self,
        *,
        session_ref: str,
        project_id: str = "",
        label: str = "",
        thread_title: str = "",
        mode: str = "resume",
        client_request_id: str = "",
    ) -> SessionBinding:
        """User confirmed a Maestro-returned candidate (or create)."""
        ref = (session_ref or "").strip()
        if not ref and mode != "create":
            raise ValueError("session_ref required to confirm binding")
        now = time.time()
        binding = SessionBinding(
            session_ref=ref,
            project_id=(project_id or "").strip(),
            label=(label or "").strip(),
            thread_title=(thread_title or "").strip(),
            confirmed_at=now,
            last_validated_at=now,
            last_client_request_id=(client_request_id or "").strip(),
            mode=(mode or "resume").strip() or "resume",
        )
        with self._lock:
            if self._active is not None and self._active.session_ref:
                # Keep previous confirmed refs briefly for audit.
                prev = self._active
                self._history = [
                    h for h in self._history if h.session_ref != prev.session_ref
                ]
                self._history.insert(0, prev)
                self._history = self._history[:8]
            self._active = binding
            self._pending = None
            self._save_unlocked()
        return binding

    def touch_validated(self, *, client_request_id: str = "") -> None:
        with self._lock:
            if self._active is None:
                return
            self._active.last_validated_at = time.time()
            if client_request_id:
                self._active.last_client_request_id = client_request_id.strip()
            self._save_unlocked()

    def _load(self) -> None:
        try:
            if not self._path.is_file():
                return
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(raw, dict):
            return
        self._active = SessionBinding.from_dict(raw.get("active"))
        hist = raw.get("history") or []
        self._history = []
        if isinstance(hist, list):
            for item in hist:
                if isinstance(item, dict):
                    b = SessionBinding.from_dict(item)
                    if b is not None:
                        self._history.append(b)
        self._pending = PendingConfirmation.from_dict(raw.get("pending"))

    def _save_unlocked(self) -> None:
        payload = {
            "version": 1,
            "active": None if self._active is None else self._active.to_dict(),
            "history": [h.to_dict() for h in self._history],
            "pending": None if self._pending is None else self._pending.to_dict(),
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(self._path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        tmp.replace(self._path)


_STORE: SessionBindingStore | None = None
_STORE_LOCK = threading.Lock()


def get_session_binding_store(path: Path | None = None) -> SessionBindingStore:
    """Process-wide store. Tests may pass an explicit path once before first use."""
    global _STORE
    with _STORE_LOCK:
        if _STORE is None:
            _STORE = SessionBindingStore(path=path)
        return _STORE


def reset_session_binding_store_for_tests(path: Path | None = None) -> SessionBindingStore:
    global _STORE
    with _STORE_LOCK:
        _STORE = SessionBindingStore(path=path)
        return _STORE
