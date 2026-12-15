"""Single source of truth for VEGA local/Maestro capabilities (agent-discoverable).

Do not duplicate this inventory in the system prompt. Expose via the
``list_vega_capabilities`` tool so Qwen can describe what exists without
claiming unimplemented powers.
"""

from __future__ import annotations

from typing import Any


# status: available | requires_consent | not_implemented
# kind: read_only | local_action | maestro | proposed
CAPABILITY_REGISTRY: tuple[dict[str, Any], ...] = (
    {
        "id": "mac_system_status",
        "kind": "read_only",
        "status": "available",
        "summary": "CPU load, memory, disk, battery, thermal notes, top processes",
        "tool": "mac_system_status",
    },
    {
        "id": "mac_list_processes",
        "kind": "read_only",
        "status": "available",
        "summary": "Inspect running processes (read-only snapshot)",
        "tool": "mac_list_processes",
    },
    {
        "id": "list_vega_capabilities",
        "kind": "read_only",
        "status": "available",
        "summary": "List registered VEGA capabilities and their availability",
        "tool": "list_vega_capabilities",
    },
    {
        "id": "terminal_open",
        "kind": "local_action",
        "status": "requires_consent",
        "summary": "Open or focus Terminal (Laya path; Preview/Execute)",
        "tool": None,
        "route": "laya",
    },
    {
        "id": "chrome_open",
        "kind": "local_action",
        "status": "requires_consent",
        "summary": "Open or focus Chrome (Laya path; Preview/Execute)",
        "tool": None,
        "route": "laya",
    },
    {
        "id": "finder_open",
        "kind": "local_action",
        "status": "requires_consent",
        "summary": "Open or focus Finder (Laya path; Preview/Execute)",
        "tool": None,
        "route": "laya",
    },
    {
        "id": "volume_controls",
        "kind": "local_action",
        "status": "requires_consent",
        "summary": "Volume up / down / mute (Laya path; Preview/Execute)",
        "tool": None,
        "route": "laya",
    },
    {
        "id": "maestro_work",
        "kind": "maestro",
        "status": "available",
        "summary": "Delegate named project investigation to Maestro via VEMA",
        "tool": "maestro_work",
    },
    {
        "id": "maestro_request_status",
        "kind": "maestro",
        "status": "available",
        "summary": "Check status of an existing Maestro request id",
        "tool": "maestro_request_status",
    },
    {
        "id": "maestro_list_sessions",
        "kind": "maestro",
        "status": "available",
        "summary": "List Maestro sessions when explicitly asked",
        "tool": "maestro_list_sessions",
    },
    {
        "id": "maestro_session_meta",
        "kind": "maestro",
        "status": "available",
        "summary": "Read metadata for a known Maestro session_ref",
        "tool": "maestro_session_meta",
    },
    {
        "id": "shell_exec",
        "kind": "proposed",
        "status": "not_implemented",
        "summary": "Arbitrary shell / terminal command execution",
        "tool": None,
        "note": "Discuss only; not available. Would require explicit future consent design.",
    },
    {
        "id": "clipboard_access",
        "kind": "proposed",
        "status": "not_implemented",
        "summary": "Read or write the system clipboard",
        "tool": None,
    },
    {
        "id": "mave",
        "kind": "proposed",
        "status": "not_implemented",
        "summary": "MAVE messaging layer",
        "tool": None,
    },
    {
        "id": "unified_message_queue",
        "kind": "proposed",
        "status": "not_implemented",
        "summary": "Unified Message Queue",
        "tool": None,
    },
)


def list_capabilities(
    *,
    include_not_implemented: bool = True,
) -> dict[str, Any]:
    items = []
    for row in CAPABILITY_REGISTRY:
        if not include_not_implemented and row.get("status") == "not_implemented":
            continue
        items.append(dict(row))
    return {
        "ok": True,
        "kind": "vega_capabilities",
        "count": len(items),
        "capabilities": items,
    }
