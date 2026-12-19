"""Trusted local operations for VEGA Core (read-only)."""
from __future__ import annotations

import json
from typing import Any, Callable


ResultFn = Callable[[], dict[str, Any]]

# Model payload must stay valid JSON. This ceiling is a fail-closed guard,
# not a character slice. A compact snapshot is expected to stay far below it.
_MODEL_PAYLOAD_CHAR_LIMIT = 6000


def system_status(*, collector: ResultFn | None = None) -> dict[str, Any]:
    """Read-only Mac snapshot via trusted host code."""
    if collector is not None:
        data = collector()
    else:
        try:
            from context.mac_awareness import mac_system_snapshot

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


def _metric_map(rows: Any) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    if not isinstance(rows, list):
        return found
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("metric"), str):
            found[row["metric"]] = row
    return found


def _ok_value(rows: dict[str, dict[str, Any]], name: str) -> Any:
    row = rows.get(name)
    if not row or row.get("status") not in (None, "ok"):
        return None
    return row.get("value")


def _gib(num_bytes: Any) -> str | None:
    if not isinstance(num_bytes, (int, float)):
        return None
    return f"{(float(num_bytes) / (1024 ** 3)):.1f} GiB"


def _unavailable(rows: dict[str, dict[str, Any]], name: str) -> bool:
    row = rows.get(name)
    return bool(row) and row.get("status") not in (None, "ok")



def _battery_state(rows: dict[str, dict[str, Any]]) -> str | None:
    charging = _ok_value(rows, "battery_charging")
    if charging is True:
        return "charging"
    if charging is False:
        return "discharging"
    raw = _ok_value(rows, "battery_raw")
    if isinstance(raw, str):
        low = raw.casefold()
        if "charged" in low:
            return "charged"
        if "ac power" in low:
            return "ac_power"
    return None


def compact_system_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    """Build a compact, complete model snapshot. Verbose collector rows stay out."""
    result = payload.get("result") if isinstance(payload.get("result"), dict) else payload
    if not isinstance(result, dict):
        return {
            "ok": False,
            "operation": "system_status",
            "error": "invalid_snapshot",
        }
    if result.get("ok") is False or payload.get("ok") is False:
        return {
            "ok": False,
            "operation": "system_status",
            "error": result.get("error") or payload.get("error") or "collector_failed",
        }

    sections = result.get("sections")
    if not isinstance(sections, dict):
        memory = result.get("memory") if isinstance(result.get("memory"), dict) else {}
        compact_memory: dict[str, Any] = {}
        if "physical_bytes" in memory:
            compact_memory["installed_ram"] = _gib(memory.get("physical_bytes"))
            compact_memory["installed_ram_bytes"] = memory.get("physical_bytes")
        if "physical_gib" in memory and "installed_ram" not in compact_memory:
            compact_memory["installed_ram"] = f"{memory.get('physical_gib')} GiB"
        if "used_percent" in memory:
            compact_memory["used_ram_percent"] = memory.get("used_percent")
        if "pressure" in memory:
            compact_memory["pressure"] = memory.get("pressure")
        return {
            "ok": True,
            "operation": "system_status",
            "memory": compact_memory,
            "note": "Installed RAM is physical memory. Used and available values are separate.",
        }

    host = _metric_map(sections.get("host"))
    load = _metric_map(sections.get("load"))
    cpu = _metric_map(sections.get("cpu"))
    memory = _metric_map(sections.get("memory"))
    storage = _metric_map(sections.get("storage"))
    battery = _metric_map(sections.get("battery"))
    thermal = _metric_map(sections.get("thermal"))

    system_name = _ok_value(host, "system")
    release = _ok_value(host, "release")
    os_label = " ".join(str(part) for part in (system_name, release) if part)

    installed = _ok_value(memory, "mem_physical_total_bytes")
    used = _ok_value(memory, "mem_used_approx_bytes")
    available = _ok_value(memory, "mem_available_approx_bytes")
    free = _ok_value(memory, "mem_free_bytes")

    compact: dict[str, Any] = {
        "ok": True,
        "operation": "system_status",
        "host": {
            "hostname": _ok_value(host, "hostname"),
            "operating_system": os_label or None,
            "machine": _ok_value(host, "machine"),
        },
        "cpu": {
            "logical_cores": _ok_value(load, "cpu_count_logical"),
            "busy_percent_sum": _ok_value(cpu, "cpu_busy_percent_sum"),
            "busy_percent_per_core": _ok_value(cpu, "cpu_busy_percent_approx_per_core"),
        },
        "load": {
            "1_minute": _ok_value(load, "load_1m"),
            "5_minutes": _ok_value(load, "load_5m"),
            "15_minutes": _ok_value(load, "load_15m"),
        },
        "memory": {
            "installed_ram": _gib(installed),
            "installed_ram_bytes": installed,
            "used_ram_approx": _gib(used),
            "used_ram_approx_bytes": used,
            "available_ram_approx": _gib(available),
            "available_ram_approx_bytes": available,
            "free_ram": _gib(free),
            "free_ram_bytes": free,
            "used_ram_approx_percent": _ok_value(
                memory, "mem_used_approx_percent_of_physical"
            ),
            "pressure": _ok_value(memory, "memory_pressure_heuristic"),
            "note": (
                "installed_ram is physical memory from hw.memsize. "
                "used_ram_approx, available_ram_approx, and free_ram are different measures."
            ),
        },
        "storage": {
            "total": _gib(_ok_value(storage, "disk_total_bytes")),
            "used": _gib(_ok_value(storage, "disk_used_bytes")),
            "free": _gib(_ok_value(storage, "disk_free_bytes")),
            "used_percent": _ok_value(storage, "disk_used_percent"),
        },
        "battery": {
            "percent": _ok_value(battery, "battery_percent"),
            "charging": _ok_value(battery, "battery_charging"),
            "state": _battery_state(battery),
        },
        "thermal": {
            "cpu_thermal_level": _ok_value(thermal, "cpu_thermal_level"),
            "note": "cpu_thermal_level is a relative level, not degrees Celsius.",
        },
    }

    if _unavailable(battery, "battery_percent") and compact["battery"]["percent"] is None:
        compact["battery"]["status"] = "unavailable"
    thermal_raw = _ok_value(thermal, "thermal_pmset_raw")
    if isinstance(thermal_raw, str) and thermal_raw.strip():
        compact["thermal"]["status"] = thermal_raw.strip().splitlines()[0][:160]
    elif _unavailable(thermal, "cpu_thermal_level") and compact["thermal"]["cpu_thermal_level"] is None:
        compact["thermal"]["status"] = "unavailable"

    return compact


def format_system_status_for_model(payload: dict[str, Any]) -> str:
    """Return valid compact JSON for the response-only round. Never slice JSON."""
    compact = compact_system_snapshot(payload)
    text = json.dumps(compact, ensure_ascii=False, indent=2)
    json.loads(text)
    if len(text) > _MODEL_PAYLOAD_CHAR_LIMIT:
        safe = {
            "ok": False,
            "operation": "system_status",
            "error": "compact_snapshot_exceeded_budget",
            "chars": len(text),
        }
        return json.dumps(safe, ensure_ascii=False, indent=2)
    return text
