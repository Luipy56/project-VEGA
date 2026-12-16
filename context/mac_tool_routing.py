"""Host-side Mac awareness tool routing (do not rely on the model alone).

Streaming Qwen often promises to check RAM/processes/thermals without issuing a
tool call. This module detects those asks and forces the read-only collectors.
"""

from __future__ import annotations

import re
from typing import Any


_MAC_STATUS = re.compile(
    r"\b(?:"
    # Bare memoria/memory removed: conversational "buena memoria" must not force tools.
    # Keep explicit RAM / Mac / system / hardware cues.
    r"ram|swap|disk|disco|storage|battery|bater[ií]a|"
    r"load|carga|cpu|processor|procesador|how is my mac|c[oó]mo est[aá] (?:mi )?mac|"
    r"mac (?:doing|health|status)|system (?:status|health|load)|"
    r"overheat\w*|sobrecalent\w*|thermal|t[eé]rmic\w*|temperature|temperatura|"
    r"hot|caliente|fan|ventilador|"
    r"(?:total|installed|physical|free|disponible|available)\s+(?:ram|memory|memoria)|"
    r"(?:cu[aá]nta|cuanta)\s+(?:ram|memoria)|"
    r"(?:memoria|memory)\s+(?:ram|total|instalad\w*|f[ií]sic\w*|libre|free|available|disponible)"
    r")\b",
    re.IGNORECASE,
)

_PROCESS = re.compile(
    r"(?:"
    r"\b("
    r"process(?:es)?|proceso(?:s)?|prossess(?:es)?|procesos|"
    r"top process|what(?:'s| is) running|"
    r"qu[eé] (?:est[aá] )?corriendo|"
    r"running (?:apps|applications|programs|aplicaciones)|"
    r"(?:top|biggest|heaviest) (?:apps|applications|programs|aplicaciones)|"
    r"(?:cpu|memory|ram|memoria)\s+(?:hog|hogs|pig|pigs)|"
    r"(?:hogging|eating|consuming)\s+(?:my\s+)?(?:cpu|memory|ram|memoria)|"
    r"who(?:'s| is) using|"
    r"activity monitor|monitor de actividad|"
    r"resource(?:s)?\s+(?:hog|hogs)"
    r")\b"
    r")",
    re.IGNORECASE,
)

_CAPABILITIES = re.compile(
    r"(?:"
    r"\b(what can you do|qu[eé] puedes (?:hacer)|capabilities|"
    r"what (?:tools|abilities)|list (?:your )?capabilities|"
    r"do you have access|tienes acceso"
    r")\b"
    r")",
    re.IGNORECASE,
)


def select_mac_awareness_tool(text: str) -> str | None:
    """Return forced tool name for this user text, or None."""
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    if _CAPABILITIES.search(cleaned):
        return "list_vega_capabilities"
    if _PROCESS.search(cleaned):
        return "mac_list_processes"
    if _MAC_STATUS.search(cleaned):
        return "mac_system_status"
    return None


def format_mac_tool_context(tool_name: str, tool_json: str) -> str:
    """Build host-injected context the model must treat as measured facts."""
    return (
        f"[HOST_MAC_TELEMETRY tool={tool_name}]\n"
        f"{tool_json}\n"
        "[/HOST_MAC_TELEMETRY]\n"
        "Answer in one or two concise English sentences using ONLY these measured "
        "values. Cite approximate figures with units. Distinguish CPU usage from "
        "load average, and thermal state from CPU temperature in Celsius. If a "
        "metric status is unavailable, say so. Do not invent missing sensors. Do "
        "not promise to check later - the measurement already ran. Do not open "
        "with an identity or TTS-capability preamble. For RAM: mem_physical_total_bytes "
        "is installed capacity from hw.memsize; never call free or available memory "
        "the total. Prefer GiB for binary (1024-based) and GB for decimal (1000-based); "
        "do not swap those labels."
    )


def summarize_mac_tool_for_speech(tool_name: str, payload: dict[str, Any]) -> str:
    """Deterministic short English fallback if the model still fails."""
    if tool_name == "list_vega_capabilities":
        caps = payload.get("capabilities") or []
        avail = [c.get("id") for c in caps if c.get("status") == "available"]
        return (
            "I currently expose "
            + (", ".join(str(x) for x in avail[:6]) or "no listed tools")
            + " as available capabilities."
        )
    if tool_name == "mac_list_processes":
        metrics = payload.get("metrics") or []
        top = None
        for row in metrics:
            if row.get("metric") == "top_processes" and isinstance(row.get("value"), list):
                top = row["value"]
                break
        if not top:
            return "I could not read the process list from this Mac."
        names = [str(p.get("command") or "?") for p in top[:3]]
        return "Top processes by CPU right now: " + ", ".join(names) + "."

    sections = payload.get("sections") or {}
    mem_rows = {r.get("metric"): r for r in (sections.get("memory") or [])}
    total = mem_rows.get("mem_physical_total_bytes") or {}
    total_b = total.get("value") if total.get("status") == "ok" else None
    free = mem_rows.get("mem_free_bytes") or {}
    free_b = free.get("value") if free.get("status") == "ok" else None
    avail = mem_rows.get("mem_available_approx_bytes") or {}
    avail_b = avail.get("value") if avail.get("status") == "ok" else None
    therm = {r.get("metric"): r for r in (sections.get("thermal") or [])}
    cpu_t = therm.get("cpu_temperature_celsius") or {}
    parts: list[str] = []
    if isinstance(total_b, (int, float)):
        parts.append(
            f"physical RAM is {total_b / (1024**3):.1f} GiB "
            f"(binary, 1024-based) / {total_b / (1000**3):.1f} GB "
            f"(decimal, 1000-based) from hw.memsize"
        )
    if isinstance(free_b, (int, float)):
        parts.append(f"about {free_b / (1024**3):.1f} GiB is free")
    if isinstance(avail_b, (int, float)):
        parts.append(f"about {avail_b / (1024**3):.1f} GiB is approximately available")
    load_rows = {r.get("metric"): r for r in (sections.get("load") or [])}
    load1 = load_rows.get("load_1m") or {}
    if load1.get("status") == "ok" and isinstance(load1.get("value"), (int, float)):
        parts.append(f"1-minute load is {load1['value']}")
    if cpu_t.get("status") == "unavailable":
        parts.append("numeric CPU temperature is unavailable from a verified sensor")
    level = therm.get("cpu_thermal_level") or {}
    if level.get("status") == "ok" and level.get("value") is not None:
        parts.append(f"CPU thermal level reads {level['value']}")
    if not parts:
        return "I collected Mac telemetry, but key readings were unavailable."
    return "On this Mac, " + "; ".join(parts) + "."
