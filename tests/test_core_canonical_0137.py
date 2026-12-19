"""Offline checks for canonical Core 0.0.138. No live inference."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.agent_local_client import agent_backend_name
from context.vega_core.core import VegaCore
from context.vega_core.operations import (
    compact_system_snapshot,
    format_system_status_for_model,
)
from version import __version__, format_version


def _sample_snapshot() -> dict:
    def row(metric, value, unit=""):
        return {
            "metric": metric,
            "value": value,
            "unit": unit,
            "source": "fixture",
            "timestamp": "2026-12-19T00:56:46+01:00",
            "status": "ok",
        }

    memory = [
        row("mem_physical_total_bytes", 38654705664, "bytes"),
        row("mem_free_bytes", 9785507840, "bytes"),
        row("mem_used_approx_bytes", 12000000000, "bytes"),
        row("mem_available_approx_bytes", 20000000000, "bytes"),
        row("mem_used_approx_percent_of_physical", 31.0, "percent"),
        row("memory_pressure_heuristic", "normal"),
    ]
    # Pad collector metadata so the old 2500-character slice would cut JSON.
    filler = [
        row(f"detail_{i}", "x" * 80)
        for i in range(40)
    ]
    return {
        "ok": True,
        "operation": "system_status",
        "result": {
            "ok": True,
            "kind": "mac_system_snapshot",
            "collected_at": "2026-12-19T00:56:46+01:00",
            "sections": {
                "host": [
                    row("hostname", "Yoels-MacBook-Pro.local"),
                    row("system", "Darwin"),
                    row("release", "24.6.0"),
                    row("machine", "arm64"),
                ],
                "load": [
                    row("load_1m", 2.455),
                    row("load_5m", 2.263),
                    row("load_15m", 2.164),
                    row("cpu_count_logical", 14, "cores"),
                ],
                "cpu": [
                    row("cpu_busy_percent_sum", 137.0, "percent"),
                    row("cpu_busy_percent_approx_per_core", 9.8, "percent"),
                ],
                "memory": memory + filler,
                "storage": [
                    row("disk_total_bytes", 994662584320, "bytes"),
                    row("disk_used_bytes", 400000000000, "bytes"),
                    row("disk_free_bytes", 594662584320, "bytes"),
                    row("disk_used_percent", 40.2, "percent"),
                ],
                "battery": [
                    row("battery_percent", 80, "percent"),
                    row("battery_charging", False),
                ],
                "thermal": [
                    row("cpu_thermal_level", 0, "level"),
                ],
                "processes": [row("process_rows", 5)],
            },
        },
    }


class CanonicalCoreTests(unittest.TestCase):
    def test_version_is_normal_0137(self) -> None:
        self.assertEqual(__version__, "0.0.138")
        self.assertEqual(format_version(), "v0.0.138")
        self.assertNotIn("fork", __version__)

    def test_default_backend_is_core_and_explicit_legacy_still_selectable(self) -> None:
        self.assertEqual(agent_backend_name({}), "vega_core")
        self.assertEqual(
            agent_backend_name({"agent": {"backend": "pydantic_ai"}}),
            "pydantic_ai",
        )

    def test_compact_snapshot_is_valid_and_keeps_installed_ram(self) -> None:
        payload = _sample_snapshot()
        raw = json.dumps(payload, ensure_ascii=False, indent=2)
        self.assertGreater(len(raw), 2500)
        text = format_system_status_for_model(payload)
        parsed = json.loads(text)
        self.assertTrue(parsed["ok"])
        memory = parsed["memory"]
        self.assertEqual(memory["installed_ram_bytes"], 38654705664)
        self.assertEqual(memory["installed_ram"], "36.0 GiB")
        self.assertIn("used_ram_approx", memory)
        self.assertIn("available_ram_approx", memory)
        self.assertIn("free_ram", memory)
        self.assertNotEqual(memory["installed_ram"], memory["free_ram"])
        self.assertNotIn("timestamp", text)
        self.assertNotIn("sysctl", text)
        self.assertNotIn("processes", parsed)
        self.assertLess(len(text), 2500)
        compact = compact_system_snapshot(payload)
        self.assertEqual(compact["host"]["operating_system"], "Darwin 24.6.0")
        self.assertEqual(compact["storage"]["used_percent"], 40.2)
        self.assertEqual(compact["battery"]["percent"], 80)

    def test_response_only_round_keeps_original_request(self) -> None:
        seen: list[list[dict[str, str]]] = []

        def provider(messages, meta):
            seen.append(messages)
            if meta.get("response_only"):
                return json.dumps({"speech": "This Mac has 36.0 GiB of installed RAM."})
            return json.dumps(
                {
                    "speech": "Checking system status.",
                    "actions": [{"operation": "system_status"}],
                }
            )

        core = VegaCore(
            execute_allowed=True,
            system_status_collector=lambda: _sample_snapshot()["result"],
        )
        result = core.turn(
            "Cuanta Ram tiene mi mac?",
            provider=provider,
        )
        self.assertTrue(result.ok)
        self.assertEqual(len(seen), 2)
        second = "\n".join(m["content"] for m in seen[1])
        self.assertIn("Cuanta Ram tiene mi mac?", second)
        self.assertIn("38654705664", second)
        self.assertIn("36.0 GiB", second)
        self.assertNotIn("timestam\n", second)
        json.loads(
            second.split("=== VERIFIED_OPERATION_RESULT (trusted host data) ===", 1)[1]
            .split("Format a user-facing response.", 1)[0]
            .strip()
        )

    def test_cancel_during_second_inference_publishes_nothing(self) -> None:
        core = VegaCore(
            execute_allowed=True,
            system_status_collector=lambda: _sample_snapshot()["result"],
        )

        def provider(messages, meta):
            if meta.get("response_only"):
                core.cancel_requested = True
                return json.dumps({"speech": "This Mac has 36.0 GiB of installed RAM."})
            return json.dumps(
                {
                    "speech": "Checking system status.",
                    "actions": [{"operation": "system_status"}],
                }
            )

        result = core.turn("Cuanta Ram tiene mi mac?", provider=provider)
        self.assertFalse(result.published)
        self.assertEqual(result.validation_error, "canceled")
        self.assertFalse(result.speech)


if __name__ == "__main__":
    unittest.main()
