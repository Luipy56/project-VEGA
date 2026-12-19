"""Authorize and execute validated actions. Fail closed. No agent loop."""
from __future__ import annotations

from typing import Any, Callable

from .operations import format_system_status_for_model, system_status


class DispatchError(RuntimeError):
    pass


def dispatch_actions(
    actions: list[dict[str, str]],
    *,
    execute_allowed: bool = False,
    cancel_requested: bool = False,
    system_status_collector: Callable[[], dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Execute independent actions sequentially.

    Authorization is host-owned (`execute_allowed`). Model output never grants it.
    """
    if cancel_requested:
        raise DispatchError("canceled")
    if not actions:
        return []
    if not execute_allowed:
        return [
            {
                "ok": False,
                "operation": a.get("operation"),
                "status": "denied",
                "error": "execute_not_allowed",
                "message": "Preview mode: operations not executed",
                "model_valid": True,
                "operation_success": False,
            }
            for a in actions
        ]

    results: list[dict[str, Any]] = []
    for action in actions:
        if cancel_requested:
            raise DispatchError("canceled")
        op = action.get("operation")
        if op == "system_status":
            payload = system_status(collector=system_status_collector)
            ok = bool(payload.get("ok", True))
            results.append(
                {
                    **payload,
                    "status": "ok" if ok else "failed",
                    "model_valid": True,
                    "operation_success": ok,
                }
            )
        else:
            raise DispatchError(f"unsupported operation at dispatch: {op}")
    return results


def maybe_needs_followup_inference(results: list[dict[str, Any]]) -> str | None:
    """If ops returned verified data that needs NL formatting, return blob."""
    if not results:
        return None
    blobs = []
    for r in results:
        if (
            r.get("operation") == "system_status"
            and r.get("operation_success") is True
            and r.get("ok") is not False
        ):
            blobs.append(format_system_status_for_model(r))
    if not blobs:
        return None
    return "\n\n".join(blobs)


def any_operation_failed(results: list[dict[str, Any]]) -> bool:
    return any(not r.get("operation_success", False) for r in results)
