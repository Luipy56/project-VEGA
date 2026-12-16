"""Authorize and execute validated actions. Fail closed. No agent loop."""
from __future__ import annotations

from typing import Any, Callable

from operations import format_system_status_for_model, system_status


class DispatchError(RuntimeError):
    pass


def dispatch_actions(
    actions: list[dict[str, str]],
    *,
    execute_allowed: bool = True,
    cancel_requested: bool = False,
    system_status_collector: Callable[[], dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Execute independent actions sequentially. No partial execution on prior failure."""
    if cancel_requested:
        raise DispatchError("canceled")
    if not actions:
        return []
    if not execute_allowed:
        # Preview: do not run; return authorization denial for all
        return [
            {
                "ok": False,
                "operation": a.get("operation"),
                "error": "execute_not_allowed",
                "message": "Preview mode: operations not executed",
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
            results.append(payload)
        else:
            # Should be unreachable after validation
            raise DispatchError(f"unsupported operation at dispatch: {op}")
    return results


def maybe_needs_followup_inference(results: list[dict[str, Any]]) -> str | None:
    """If ops returned data that needs natural-language formatting, return verified blob."""
    if not results:
        return None
    # Only when we have successful system_status and no speech was planned by caller
    blobs = []
    for r in results:
        if r.get("operation") == "system_status" and r.get("ok") is not False:
            blobs.append(format_system_status_for_model(r))
    if not blobs:
        return None
    return "\n\n".join(blobs)
