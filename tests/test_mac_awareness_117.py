#!/usr/bin/env python3
"""Mac awareness + capability registry tests for VEGA 0.0.117."""

from __future__ import annotations

import unittest

from context.capability_registry import CAPABILITY_REGISTRY, list_capabilities
from context.mac_awareness import mac_system_snapshot


class MacAwarenessTests(unittest.TestCase):
    def test_snapshot_structured_and_honest(self) -> None:
        snap = mac_system_snapshot(process_limit=5)
        self.assertTrue(snap.get("ok"))
        sections = snap["sections"]
        for key in ("load", "cpu", "memory", "storage", "battery", "thermal", "processes"):
            self.assertIn(key, sections)
            self.assertIsInstance(sections[key], list)
            self.assertGreater(len(sections[key]), 0)
        # Every metric row has required keys.
        for rows in sections.values():
            for row in rows:
                for k in ("metric", "value", "unit", "source", "timestamp", "status"):
                    self.assertIn(k, row)
        # CPU °C must not be invented as ok.
        thermal = {r["metric"]: r for r in sections["thermal"]}
        cpu_t = thermal.get("cpu_temperature_celsius")
        self.assertIsNotNone(cpu_t)
        assert cpu_t is not None
        self.assertEqual(cpu_t["status"], "unavailable")
        self.assertIsNone(cpu_t["value"])

    def test_capability_registry_distinguishes_states(self) -> None:
        payload = list_capabilities(include_not_implemented=True)
        self.assertTrue(payload["ok"])
        by_id = {c["id"]: c for c in payload["capabilities"]}
        self.assertEqual(by_id["mac_system_status"]["status"], "available")
        self.assertEqual(by_id["terminal_open"]["status"], "requires_consent")
        self.assertEqual(by_id["shell_exec"]["status"], "not_implemented")
        # No duplicate prompt inventory: registry is the sole catalog.
        self.assertGreaterEqual(len(CAPABILITY_REGISTRY), 10)


if __name__ == "__main__":
    unittest.main()
