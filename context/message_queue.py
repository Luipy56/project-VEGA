"""VEGA 0.0.123 - application-level Message Queue for complete assistant turns.

Owns FIFO lifecycle for user (and future external) requests. Does NOT replace
SpeechQueue: one turn stays active until processing AND associated speech
playback complete or are canceled. Thread-safe; at most one running turn.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

TERMINAL_STATUSES = frozenset({"completed", "failed", "canceled"})
DEFAULT_MAX_PENDING = 8


def _mq_log(event: str, **fields: Any) -> None:
    try:
        from listen.logging_util import log_event

        log_event("mq", event, level="INFO", **fields)
    except Exception:
        pass


@dataclass
class QueueItem:
    request_id: str
    source: str
    kind: str
    text: str
    enqueued_at: float
    execute_allowed: bool
    status: str = "queued"
    epoch: int = 0
    meta: dict[str, Any] = field(default_factory=dict)
    outcome: dict[str, Any] | None = None
    error: str | None = None

    def to_public(self) -> dict[str, Any]:
        preview = self.text[:80] + ("..." if len(self.text) > 80 else "")
        return {
            "request_id": self.request_id,
            "source": self.source,
            "kind": self.kind,
            "text": self.text,
            "enqueued_at": self.enqueued_at,
            "execute_allowed": bool(self.execute_allowed),
            "status": self.status,
            "epoch": int(self.epoch),
            "error": self.error,
            "preview": preview,
        }


TurnRunner = Callable[[QueueItem], dict[str, Any]]
SpeechWaiter = Callable[[QueueItem, threading.Event], str]
CancelHooks = Callable[[QueueItem], None]


class MessageQueue:
    """Authoritative coordinator: enqueue, S/N (stop/next), FIFO drain, one active turn."""

    def __init__(
        self,
        *,
        turn_runner: TurnRunner,
        speech_waiter: SpeechWaiter | None = None,
        cancel_hooks: CancelHooks | None = None,
        max_pending: int = DEFAULT_MAX_PENDING,
        on_outcome: Callable[[QueueItem, dict[str, Any]], None] | None = None,
        name: str = "message-queue",
    ) -> None:
        self._turn_runner = turn_runner
        self._speech_waiter = speech_waiter
        self._cancel_hooks = cancel_hooks
        self._max_pending = max(1, int(max_pending))
        self._on_outcome = on_outcome
        self._name = name

        self._lock = threading.RLock()
        self._cv = threading.Condition(self._lock)
        self._pending: list[QueueItem] = []
        self._active: QueueItem | None = None
        self._epoch = 0
        self._stop = False
        self._cancel_active = threading.Event()
        self._last_outcome: dict[str, Any] | None = None
        self._last_outcome_seq = 0
        self._reject_reason: str | None = None
        self._history: list[dict[str, Any]] = []
        self._worker = threading.Thread(
            target=self._worker_loop, name=name, daemon=True
        )
        self._worker.start()

    def enqueue(
        self,
        text: str,
        *,
        execute_allowed: bool,
        source: str = "user",
        kind: str = "command",
        meta: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        text = (text or "").strip()
        if not text:
            return {"ok": False, "error": "Empty input", "code": "empty"}
        with self._cv:
            pending_count = len(self._pending)
            if pending_count >= self._max_pending:
                self._reject_reason = "queue_full"
                return {
                    "ok": False,
                    "error": (
                        f"Message queue full ({self._max_pending} pending). "
                        "Wait for a turn to finish or remove a pending request."
                    ),
                    "code": "queue_full",
                    "max_pending": self._max_pending,
                    "pending": pending_count,
                    "snapshot": self._snapshot_unlocked(),
                }
            item = QueueItem(
                request_id=request_id or uuid.uuid4().hex[:12],
                source=str(source or "user"),
                kind=str(kind or "command"),
                text=text,
                enqueued_at=time.time(),
                execute_allowed=bool(execute_allowed),
                status="queued",
                epoch=self._epoch,
                meta=dict(meta or {}),
            )
            started = self._active is None and pending_count == 0
            self._pending.append(item)
            self._cv.notify_all()
            snap = self._snapshot_unlocked()
        _mq_log(
            "enqueued",
            request_id=item.request_id,
            source=item.source,
            kind=item.kind,
            text_len=len(item.text),
            execute_allowed=item.execute_allowed,
            started=started,
            pending=snap["pending_count"],
        )
        return {
            "ok": True,
            "queued": True,
            "started": started,
            "request_id": item.request_id,
            "position": pending_count + (0 if started else 1),
            "execute_allowed": item.execute_allowed,
            "snapshot": snap,
        }

    def stop_next(
        self,
        target_request_id: str | None = None,
        *,
        client_click_ms: float | None = None,
    ) -> dict[str, Any]:
        """Cancel the active turn if it matches target_request_id (idempotent).

        When target_request_id is set and the active turn is already a different
        request (or idle), this is a no-op: repeated S/N clicks must not cancel
        the newly dispatched next turn.
        """
        handler_entry_ms = time.time() * 1000.0
        target = str(target_request_id or "").strip() or None
        with self._cv:
            active = self._active
            active_id = None if active is None else active.request_id
            snap_before = self._snapshot_unlocked()
            if target is not None and active_id != target:
                _mq_log(
                    "stop_next_idempotent",
                    target_request_id=target,
                    active_request_id=active_id,
                    client_click_ms=client_click_ms,
                    handler_entry_ms=handler_entry_ms,
                )
                return {
                    "ok": True,
                    "action": "idempotent_noop",
                    "reason": "target_not_active",
                    "target_request_id": target,
                    "active_request_id": active_id,
                    "canceled_request_id": None,
                    "pending": len(self._pending),
                    "snapshot": snap_before,
                    "before": snap_before,
                    "client_click_ms": client_click_ms,
                    "handler_entry_ms": handler_entry_ms,
                    "cancel_applied_ms": None,
                    "audio_terminated_ms": None,
                }
            self._epoch += 1
            self._cancel_active.set()
            hooks_item = active
        cancel_applied_ms = time.time() * 1000.0
        if hooks_item is not None:
            _mq_log(
                "stop_next",
                request_id=hooks_item.request_id,
                target_request_id=target,
                pending=len(snap_before.get("pending") or []),
                client_click_ms=client_click_ms,
                handler_entry_ms=handler_entry_ms,
                cancel_applied_ms=cancel_applied_ms,
            )
        audio_terminated_ms = None
        if hooks_item is not None and self._cancel_hooks is not None:
            try:
                self._cancel_hooks(hooks_item)
            except Exception:
                pass
            audio_terminated_ms = time.time() * 1000.0
        with self._cv:
            self._cv.notify_all()
            snap = self._snapshot_unlocked()
            return {
                "ok": True,
                "action": "stop_next",
                "target_request_id": target,
                "canceled_request_id": (
                    None if hooks_item is None else hooks_item.request_id
                ),
                "pending": len(self._pending),
                "snapshot": snap,
                "before": snap_before,
                "client_click_ms": client_click_ms,
                "handler_entry_ms": handler_entry_ms,
                "cancel_applied_ms": cancel_applied_ms,
                "audio_terminated_ms": audio_terminated_ms,
            }

    def cancel_pending(self, request_id: str) -> dict[str, Any]:
        rid = str(request_id or "").strip()
        with self._cv:
            for i, item in enumerate(self._pending):
                if item.request_id == rid:
                    item = self._pending.pop(i)
                    self._set_terminal(item, "canceled", error="removed_from_queue")
                    self._remember(item)
                    self._cv.notify_all()
                    _mq_log("pending_removed", request_id=rid)
                    return {
                        "ok": True,
                        "removed": True,
                        "request_id": rid,
                        "snapshot": self._snapshot_unlocked(),
                    }
            if self._active is not None and self._active.request_id == rid:
                return {
                    "ok": False,
                    "error": "Cannot remove the active turn; use S/N",
                    "code": "active",
                    "snapshot": self._snapshot_unlocked(),
                }
            return {
                "ok": False,
                "error": "Pending request not found",
                "code": "not_found",
                "snapshot": self._snapshot_unlocked(),
            }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._snapshot_unlocked()

    def last_outcome(self) -> dict[str, Any] | None:
        with self._lock:
            if self._last_outcome is None:
                return None
            return dict(self._last_outcome)

    def shutdown(self, *, timeout: float = 2.0) -> None:
        with self._cv:
            self._stop = True
            self._cancel_active.set()
            self._cv.notify_all()
        self._worker.join(timeout=timeout)

    def _worker_loop(self) -> None:
        while not self._stop:
            with self._cv:
                while not self._stop and (
                    self._active is not None or not self._pending
                ):
                    self._cv.wait(timeout=0.25)
                if self._stop:
                    return
                if self._active is not None or not self._pending:
                    continue
                item = self._take_next_unlocked()
                run_epoch = self._epoch

            while item is not None and not self._stop:
                self._execute_active(item, run_epoch)
                with self._cv:
                    if self._active is not item:
                        item = None
                        break
                    # Atomic handoff: keep busy=true while pending remains.
                    if self._pending:
                        item = self._take_next_unlocked()
                        run_epoch = self._epoch
                    else:
                        self._active = None
                        self._cancel_active.clear()
                        self._cv.notify_all()
                        item = None

    def _take_next_unlocked(self) -> QueueItem:
        item = self._pending.pop(0)
        item.status = "running"
        item.epoch = self._epoch
        self._active = item
        self._cancel_active.clear()
        self._cv.notify_all()
        return item

    def _execute_active(self, item: QueueItem, run_epoch: int) -> None:
        _mq_log(
            "dispatched",
            request_id=item.request_id,
            text_len=len(item.text),
            mq_epoch=run_epoch,
        )
        outcome: dict[str, Any] | None = None
        error: str | None = None
        canceled = False
        try:
            if self._cancel_active.is_set() or run_epoch != self._read_epoch():
                canceled = True
            else:
                _mq_log("execution_started", request_id=item.request_id)
                outcome = self._turn_runner(item)
                _mq_log(
                    "execution_finished",
                    request_id=item.request_id,
                    state=str((outcome or {}).get("state") or ""),
                )
                if self._cancel_active.is_set() or run_epoch != self._read_epoch():
                    canceled = True
                elif outcome is not None:
                    # Publish validated text now. Do not wait for TTS drain.
                    with self._cv:
                        if self._active is item and run_epoch == self._epoch:
                            outcome["mq_published_early"] = True
                            item.outcome = outcome
                            self._publish_outcome(item, outcome)
                if canceled:
                    pass
                elif self._speech_waiter is not None and not canceled:
                    out_state = str((outcome or {}).get("state") or "")
                    skip_speech = bool((outcome or {}).get("skip_speech"))
                    # 0.0.131: Rejected/Error/Cancelled with no audio must release MQ.
                    if skip_speech or out_state in {
                        "Rejected",
                        "Error",
                        "Failed",
                        "Cancelled",
                        "Timeout",
                    }:
                        wait_result = "silent_no_audio"
                        _mq_log(
                            "speech_finished",
                            request_id=item.request_id,
                            wait_result=wait_result,
                            skipped_for_state=out_state or None,
                        )
                    else:
                        _mq_log("speech_started", request_id=item.request_id)
                        wait_result = self._speech_waiter(item, self._cancel_active)
                        _mq_log(
                            "speech_finished",
                            request_id=item.request_id,
                            wait_result=wait_result,
                        )
                        if wait_result == "canceled" or self._cancel_active.is_set():
                            canceled = True
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
            outcome = {
                "state": "Error",
                "result_text": error,
                "request_id": item.request_id,
                "response_phase": "failed",
                "response_show_answer": True,
                "queued": False,
            }
            _mq_log(
                "execution_finished",
                request_id=item.request_id,
                state="Error",
                error=error,
            )

        with self._cv:
            if self._active is not item:
                return
            if canceled or run_epoch != self._epoch:
                self._set_terminal(item, "canceled", error="stop_next")
                if outcome is None:
                    outcome = {
                        "state": "Cancelled",
                        "result_text": "Cancelled",
                        "request_id": item.request_id,
                        "response_phase": "failed",
                        "response_show_answer": True,
                    }
                terminal = "canceled"
            elif error is not None:
                self._set_terminal(item, "failed", error=error)
                terminal = "failed"
            else:
                state = str((outcome or {}).get("state") or "")
                if state in {"Error", "error", "failed", "Failed"}:
                    self._set_terminal(item, "failed", error=state)
                    terminal = "failed"
                else:
                    self._set_terminal(item, "completed")
                    terminal = "completed"
            item.outcome = outcome
            already = bool((outcome or {}).get("mq_published_early"))
            same_answer = (
                already
                and self._last_outcome is not None
                and self._last_outcome.get("mq_request_id") == item.request_id
                and str(self._last_outcome.get("state") or "") == str((outcome or {}).get("state") or "")
                and not canceled
            )
            if not same_answer:
                if canceled and already and str((outcome or {}).get("state") or "") not in {"Cancelled", "Canceled"}:
                    # Speech cancel must not replace an already published answer.
                    kept = dict(self._last_outcome or outcome or {})
                    kept["mq_status"] = item.status
                    self._last_outcome = kept
                else:
                    self._publish_outcome(item, outcome or {})
            self._remember(item)
            _mq_log(
                "turn_completed" if terminal != "canceled" else "canceled",
                request_id=item.request_id,
                mq_status=terminal,
            )

    def _read_epoch(self) -> int:
        with self._lock:
            return self._epoch

    def _set_terminal(
        self, item: QueueItem, status: str, *, error: str | None = None
    ) -> None:
        if item.status in TERMINAL_STATUSES:
            return
        if status not in TERMINAL_STATUSES:
            raise ValueError(f"not terminal: {status}")
        item.status = status
        if error is not None:
            item.error = error

    def _remember(self, item: QueueItem) -> None:
        self._history.append(
            {
                "request_id": item.request_id,
                "status": item.status,
                "text_len": len(item.text),
                "error": item.error,
            }
        )
        if len(self._history) > 32:
            self._history = self._history[-32:]

    def _publish_outcome(self, item: QueueItem, outcome: dict[str, Any]) -> None:
        payload = dict(outcome or {})
        payload["mq_request_id"] = item.request_id
        payload["mq_status"] = item.status
        payload["mq_execute_allowed"] = bool(item.execute_allowed)
        payload["mq_source"] = item.source
        payload["mq_seq"] = self._last_outcome_seq + 1
        self._last_outcome_seq = payload["mq_seq"]
        self._last_outcome = payload
        if self._on_outcome is not None:
            try:
                self._on_outcome(item, payload)
            except Exception:
                pass

    def _snapshot_unlocked(self) -> dict[str, Any]:
        active = None if self._active is None else self._active.to_public()
        pending = [p.to_public() for p in self._pending]
        return {
            "active": active,
            "pending": pending,
            "pending_count": len(pending),
            "max_pending": self._max_pending,
            "epoch": self._epoch,
            "busy": self._active is not None,
            "has_work": self._active is not None or len(pending) > 0,
            "last_outcome_seq": self._last_outcome_seq,
            "reject_reason": self._reject_reason,
            "recent": list(self._history[-8:]),
        }


def wait_associated_speech(
    item: QueueItem,
    cancel_event: threading.Event,
    *,
    prompt_config: dict[str, Any] | None = None,
    timeout: float = 180.0,
) -> str:
    """Block until SpeechQueue playback for this turn drains.

    Uses SpeechQueue.wait_turn_drain (per-epoch Future). Must receive the same
    prompt_config the app uses for TTS enablement. Bare tts_enabled() without
    config returns False and must never be used here (0.0.123 defect: skipped).
    """
    del item  # ownership is by SpeechQueue epoch captured below
    try:
        from context.tts_local import get_speech_queue, tts_enabled
    except Exception as exc:
        return f"silent_import_error:{exc}"

    enabled = bool(tts_enabled(prompt_config))
    if not enabled:
        # Explicit silent reason (not "skipped"). TTS may still be off in config.
        return "silent_tts_disabled"

    q = get_speech_queue()
    # Capture epoch after process_text has configured the turn / enqueued speech.
    snap = q.snapshot()
    epoch = int(snap.get("epoch") or 0)
    reason = q.wait_turn_drain(
        epoch=epoch,
        cancel_event=cancel_event,
        timeout=timeout,
    )
    if reason == "canceled":
        return "canceled"
    if reason == "timeout":
        return "timeout"
    if reason == "silent_no_audio":
        return "silent_no_audio"
    if reason == "complete":
        return "complete"
    return str(reason or "complete")
