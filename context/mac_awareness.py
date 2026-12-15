"""Read-only Mac awareness collectors for VEGA (no shell-execution tool).

Every reading is structured: metric, value, unit, source, timestamp, and
error/unavailable when a sensor cannot be obtained. Never invent values.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import time
from datetime import datetime, timezone
from typing import Any


def _iso_now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _metric(
    metric: str,
    value: Any,
    *,
    unit: str = "",
    source: str,
    status: str = "ok",
    error: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "metric": metric,
        "value": value,
        "unit": unit,
        "source": source,
        "timestamp": _iso_now(),
        "status": status,
    }
    if error:
        row["error"] = error
    if extra:
        row.update(extra)
    return row


def _unavailable(metric: str, source: str, error: str) -> dict[str, Any]:
    return _metric(
        metric,
        None,
        unit="",
        source=source,
        status="unavailable",
        error=error,
    )


def _run(cmd: list[str], *, timeout: float = 4.0) -> tuple[str, str | None]:
    try:
        out = subprocess.check_output(
            cmd,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
        )
        return out, None
    except FileNotFoundError:
        return "", f"missing_binary:{cmd[0]}"
    except subprocess.TimeoutExpired:
        return "", f"timeout:{cmd[0]}"
    except subprocess.CalledProcessError as exc:
        return "", f"exit_{exc.returncode}:{cmd[0]}"
    except OSError as exc:
        return "", f"os_error:{type(exc).__name__}"


def collect_load() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        one, five, fifteen = os.getloadavg()
        rows.append(_metric("load_1m", round(one, 3), unit="loadavg", source="os.getloadavg"))
        rows.append(_metric("load_5m", round(five, 3), unit="loadavg", source="os.getloadavg"))
        rows.append(
            _metric("load_15m", round(fifteen, 3), unit="loadavg", source="os.getloadavg")
        )
    except OSError as exc:
        rows.append(_unavailable("load_1m", "os.getloadavg", str(exc)))
    try:
        rows.append(
            _metric(
                "cpu_count_logical",
                os.cpu_count(),
                unit="cores",
                source="os.cpu_count",
            )
        )
    except Exception as exc:  # noqa: BLE001
        rows.append(_unavailable("cpu_count_logical", "os.cpu_count", str(exc)))
    return rows


def collect_cpu_sample() -> list[dict[str, Any]]:
    """Best-effort instantaneous CPU busy percent via `ps` (no third-party deps)."""
    out, err = _run(["ps", "-A", "-o", "%cpu="])
    if err:
        return [_unavailable("cpu_busy_percent", "ps", err)]
    total = 0.0
    n = 0
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            total += float(line)
            n += 1
        except ValueError:
            continue
    if n == 0:
        return [_unavailable("cpu_busy_percent", "ps", "no_rows")]
    # ps %cpu can sum >100 on multi-core; report both sum and per-core approx.
    cores = os.cpu_count() or 1
    return [
        _metric(
            "cpu_busy_percent_sum",
            round(total, 1),
            unit="percent",
            source="ps -A -o %cpu",
            extra={"process_rows": n},
        ),
        _metric(
            "cpu_busy_percent_approx_per_core",
            round(total / float(cores), 1),
            unit="percent",
            source="ps -A -o %cpu / cpu_count",
            extra={"cores": cores},
        ),
    ]


def _pages_to_bytes(pages: int, page_size: int) -> int:
    return int(pages) * int(page_size)


def collect_memory() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    # Authoritative installed RAM (never infer total from free/active pages).
    out_tot, err_tot = _run(["sysctl", "-n", "hw.memsize"])
    physical_total: int | None = None
    if err_tot:
        rows.append(_unavailable("mem_physical_total_bytes", "sysctl hw.memsize", err_tot))
    else:
        raw = out_tot.strip()
        if raw.isdigit():
            physical_total = int(raw)
            rows.append(
                _metric(
                    "mem_physical_total_bytes",
                    physical_total,
                    unit="bytes",
                    source="sysctl hw.memsize",
                    extra={
                        "note": "Installed physical RAM. Do not confuse with free/available.",
                    },
                )
            )
        else:
            rows.append(
                _unavailable(
                    "mem_physical_total_bytes",
                    "sysctl hw.memsize",
                    f"non_integer:{raw[:40]!r}",
                )
            )

    page_size = 4096
    out_ps, err_ps = _run(["pagesize"])
    if not err_ps and out_ps.strip().isdigit():
        page_size = int(out_ps.strip())
    rows.append(_metric("page_size", page_size, unit="bytes", source="pagesize"))

    out, err = _run(["vm_stat"])
    if err:
        rows.append(_unavailable("memory", "vm_stat", err))
        return rows

    fields: dict[str, int] = {}
    for line in out.splitlines():
        if ":" not in line:
            continue
        key, raw = line.split(":", 1)
        digits = "".join(ch for ch in raw if ch.isdigit())
        if digits:
            fields[key.strip()] = int(digits)

    def _b(name: str) -> int | None:
        if name not in fields:
            return None
        return _pages_to_bytes(fields[name], page_size)

    free_b = _b("Pages free")
    active_b = _b("Pages active")
    inactive_b = _b("Pages inactive")
    speculative_b = _b("Pages speculative")
    wired_b = _b("Pages wired down") or _b("Pages wired")
    compressed_b = _b("Pages occupied by compressor")
    purgeable_b = _b("Pages purgeable")

    for label, val in (
        ("mem_free_bytes", free_b),
        ("mem_active_bytes", active_b),
        ("mem_inactive_bytes", inactive_b),
        ("mem_speculative_bytes", speculative_b),
        ("mem_wired_bytes", wired_b),
        ("mem_compressor_bytes", compressed_b),
        ("mem_purgeable_bytes", purgeable_b),
    ):
        if val is None:
            rows.append(_unavailable(label, "vm_stat", "field_missing"))
        else:
            rows.append(_metric(label, val, unit="bytes", source="vm_stat"))

    # Approximate used / available from page accounting (not a substitute for total).
    used_parts = [v for v in (active_b, wired_b, compressed_b) if isinstance(v, int)]
    if used_parts:
        used_b = sum(used_parts)
        rows.append(
            _metric(
                "mem_used_approx_bytes",
                used_b,
                unit="bytes",
                source="vm_stat (active+wired+compressor)",
                extra={
                    "note": "Approximate in-use pages; not equal to physical total.",
                },
            )
        )
        if physical_total is not None and physical_total > 0:
            rows.append(
                _metric(
                    "mem_used_approx_percent_of_physical",
                    round((used_b / physical_total) * 100.0, 1),
                    unit="percent",
                    source="vm_stat / hw.memsize",
                )
            )
    avail_parts = [
        v for v in (free_b, inactive_b, speculative_b, purgeable_b) if isinstance(v, int)
    ]
    if avail_parts:
        rows.append(
            _metric(
                "mem_available_approx_bytes",
                sum(avail_parts),
                unit="bytes",
                source="vm_stat (free+inactive+speculative+purgeable)",
                extra={
                    "note": "Heuristic reclaimable/available; not physical total.",
                },
            )
        )

    # Pressure heuristic from compressor + free (not Apple's private pressure API).
    if free_b is not None and compressed_b is not None:
        pressure = "elevated" if compressed_b > free_b else "normal"
        rows.append(
            _metric(
                "memory_pressure_heuristic",
                pressure,
                unit="enum",
                source="vm_stat heuristic (compressor vs free)",
                extra={"note": "Not Apple's Memory Pressure gauge; approximate only."},
            )
        )
    else:
        rows.append(
            _unavailable(
                "memory_pressure_heuristic",
                "vm_stat heuristic",
                "insufficient_fields",
            )
        )

    # Swap via sysctl
    out_sw, err_sw = _run(["sysctl", "-n", "vm.swapusage"])
    if err_sw:
        rows.append(_unavailable("swap", "sysctl vm.swapusage", err_sw))
    else:
        rows.append(
            _metric(
                "swap_usage_raw",
                out_sw.strip(),
                unit="text",
                source="sysctl vm.swapusage",
            )
        )
    return rows


def collect_storage(path: str = "/") -> list[dict[str, Any]]:
    try:
        usage = shutil.disk_usage(path)
    except OSError as exc:
        return [_unavailable("disk", f"shutil.disk_usage({path})", str(exc))]
    total = int(usage.total)
    used = int(usage.used)
    free = int(usage.free)
    pct = round((used / total) * 100.0, 1) if total else None
    return [
        _metric("disk_total_bytes", total, unit="bytes", source=f"disk_usage:{path}"),
        _metric("disk_used_bytes", used, unit="bytes", source=f"disk_usage:{path}"),
        _metric("disk_free_bytes", free, unit="bytes", source=f"disk_usage:{path}"),
        _metric(
            "disk_used_percent",
            pct,
            unit="percent",
            source=f"disk_usage:{path}",
        ),
    ]


def collect_battery() -> list[dict[str, Any]]:
    out, err = _run(["pmset", "-g", "batt"])
    if err:
        return [_unavailable("battery", "pmset -g batt", err)]
    text = out.strip()
    if not text:
        return [_unavailable("battery", "pmset -g batt", "empty")]
    rows = [
        _metric("battery_raw", text, unit="text", source="pmset -g batt"),
    ]
    # Parse percent when present.
    import re

    m = re.search(r"(\d+)\s*%", text)
    if m:
        rows.append(
            _metric(
                "battery_percent",
                int(m.group(1)),
                unit="percent",
                source="pmset -g batt",
            )
        )
    else:
        rows.append(
            _unavailable(
                "battery_percent",
                "pmset -g batt",
                "percent_not_found_desktop_or_ac_only",
            )
        )
    charging = None
    low = text.casefold()
    if "charging" in low:
        charging = True
    elif "discharging" in low:
        charging = False
    if charging is not None:
        rows.append(
            _metric("battery_charging", charging, unit="bool", source="pmset -g batt")
        )
    return rows


def collect_thermal() -> list[dict[str, Any]]:
    """Native thermal state when available; numeric CPU °C only from verified sources.

    On many Macs without sensors exposed to userland, status is unavailable.
    """
    rows: list[dict[str, Any]] = []
    out, err = _run(["pmset", "-g", "therm"])
    if err:
        rows.append(_unavailable("thermal_pmset", "pmset -g therm", err))
    else:
        text = out.strip() or ""
        if text:
            rows.append(
                _metric("thermal_pmset_raw", text, unit="text", source="pmset -g therm")
            )
        else:
            rows.append(_unavailable("thermal_pmset_raw", "pmset -g therm", "empty"))

    # Optional: CPU power clamp / thermal notes via sysctl (not °C).
    out2, err2 = _run(["sysctl", "-n", "machdep.xcpm.cpu_thermal_level"])
    if err2:
        rows.append(
            _unavailable(
                "cpu_thermal_level",
                "sysctl machdep.xcpm.cpu_thermal_level",
                err2,
            )
        )
    else:
        val = out2.strip()
        rows.append(
            _metric(
                "cpu_thermal_level",
                int(val) if val.isdigit() else val,
                unit="level",
                source="sysctl machdep.xcpm.cpu_thermal_level",
                extra={"note": "Relative level, not degrees Celsius."},
            )
        )

    # Explicit: numeric CPU temperature not claimed without a verified sensor.
    rows.append(
        _unavailable(
            "cpu_temperature_celsius",
            "none",
            "No verified userland CPU temperature sensor wired in VEGA 0.0.117",
        )
    )
    return rows


def collect_processes(limit: int = 8) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 25))
    out, err = _run(["ps", "-A", "-o", "pid=,pcpu=,pmem=,comm=", "-r"])
    if err:
        return [_unavailable("processes", "ps", err)]
    procs: list[dict[str, Any]] = []
    for line in out.splitlines():
        if len(procs) >= limit:
            break
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        pid_s, cpu_s, mem_s, comm = parts
        try:
            procs.append(
                {
                    "pid": int(pid_s),
                    "cpu_percent": float(cpu_s),
                    "mem_percent": float(mem_s),
                    "command": comm,
                }
            )
        except ValueError:
            continue
    return [
        _metric(
            "top_processes",
            procs,
            unit="list",
            source="ps -A -o pid=,pcpu=,pmem=,comm= -r",
            extra={
                "limit": limit,
                "ranked_by": "cpu_percent",
                "note": (
                    "Exact comm/path from ps. Names are host process identities, "
                    "not model guesses. Sorted by CPU percent descending."
                ),
            },
        )
    ]


def mac_system_snapshot(*, process_limit: int = 8) -> dict[str, Any]:
    """Aggregate read-only Mac health snapshot for agent tools."""
    started = time.perf_counter()
    sections = {
        "host": [
            _metric("hostname", platform.node(), unit="", source="platform.node"),
            _metric("system", platform.system(), unit="", source="platform.system"),
            _metric("release", platform.release(), unit="", source="platform.release"),
            _metric("machine", platform.machine(), unit="", source="platform.machine"),
        ],
        "load": collect_load(),
        "cpu": collect_cpu_sample(),
        "memory": collect_memory(),
        "storage": collect_storage("/"),
        "battery": collect_battery(),
        "thermal": collect_thermal(),
        "processes": collect_processes(process_limit),
    }
    return {
        "ok": True,
        "kind": "mac_system_snapshot",
        "collected_at": _iso_now(),
        "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
        "sections": sections,
    }
