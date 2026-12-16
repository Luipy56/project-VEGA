"""Trusted local operations for VEGA Core (read-only)."""
from __future__ import annotations

import json
from typing import Any, Callable


ResultFn = Callable[[], dict[str, Any]]


def system_status(*, collector: ResultFn | None = None) -> dict[str, Any]:
    """Read-only Mac snapshot via trusted host code."""
    if collector is not None:
        data = collector()
    else:
        try:
            # Optional reuse of product collector when run inside project tree.
            from context.mac_awareness import mac_system_snapshot  # type: ignore

            data = mac_system_snapshot(process_limit=5)
        except Exception as exc:  # noqa: BLE001
            data = {
                "ok": False,
                "error": "collector_unavailable",
                "message": str(exc),
            }
    return {
        "ok": bool(data.get("ok", True)) if isinstance(data, dict) else True,
        "operation": "system_status",
        "result": data,
    }


def mock_system_status() -> dict[str, Any]:
    return {
        "ok": True,
        "kind": "mac_system_snapshot",
        "memory": {
            "physical_bytes": 38654705664,
            "physical_gib": 36.0,
            "pressure": "normal",
            "used_percent": 50,
        },
        "source": "mock_fixture",
    }


def format_system_status_for_model(payload: dict[str, Any]) -> str:
    """Compact verified text for a possible second inference."""
    return json.dumps(payload, ensure_ascii=False, indent=2)[:2500]
