#!/usr/bin/env python3
"""VEGA 0.0.120: physical RAM honesty + Laya status-question safety."""

from __future__ import annotations

import unittest
from unittest import mock

from context.mac_awareness import collect_memory, collect_processes
from context.mac_tool_routing import select_mac_awareness_tool, summarize_mac_tool_for_speech
from guards import demote_action_on_status_question, lexical_reject_reason


class PhysicalMemoryTests(unittest.TestCase):
    def test_collect_memory_uses_hw_memsize(self) -> None:
        fake_total = 38654705664

        def fake_run(cmd, *, timeout=4.0):
            if cmd[:3] == ["sysctl", "-n", "hw.memsize"]:
                return str(fake_total), None
            if cmd == ["pagesize"]:
                return "16384", None
            if cmd == ["vm_stat"]:
                return 'Pages free: 100.\nPages active: 200.\nPages inactive: 50.\nPages speculative: 10.\nPages wired down: 80.\nPages occupied by compressor: 20.\nPages purgeable: 5.\n', None
            if cmd[:3] == ["sysctl", "-n", "vm.swapusage"]:
                return "total = 0.00M used = 0.00M free = 0.00M", None
            return "", "unexpected"

        with mock.patch("context.mac_awareness._run", side_effect=fake_run):
            rows = collect_memory()
        by = {r["metric"]: r for r in rows}
        self.assertEqual(by["mem_physical_total_bytes"]["status"], "ok")
        self.assertEqual(by["mem_physical_total_bytes"]["value"], fake_total)
        self.assertEqual(by["mem_physical_total_bytes"]["source"], "sysctl hw.memsize")
        self.assertEqual(by["mem_free_bytes"]["value"], 100 * 16384)
        self.assertIn("mem_available_approx_bytes", by)
        self.assertIn("mem_used_approx_bytes", by)

    def test_summary_states_physical_total_not_free_as_total(self) -> None:
        payload = {
            "sections": {
                "memory": [
                    {
                        "metric": "mem_physical_total_bytes",
                        "value": 38654705664,
                        "status": "ok",
                    },
                    {
                        "metric": "mem_free_bytes",
                        "value": 8 * 1024**3,
                        "status": "ok",
                    },
                    {
                        "metric": "mem_available_approx_bytes",
                        "value": 12 * 1024**3,
                        "status": "ok",
                    },
                ],
                "load": [],
                "thermal": [],
            }
        }
        text = summarize_mac_tool_for_speech("mac_system_status", payload)
        self.assertIn("physical ram", text.casefold())
        self.assertIn("hw.memsize", text.casefold())
        self.assertIn("36.0 GiB", text)
        self.assertNotIn("physical RAM is 8.0", text)


class LayaStatusSafetyTests(unittest.TestCase):
    def test_overheat_questions_lexically_bypass_laya(self) -> None:
        cases = [
            "Is my Mac overheating right now? Can you check temperatures?",
            "Is my Mac overheating?",
            "Mi Mac se está sobrecalentando?",
            "How much RAM do I have?",
            "How much RAM is free?",
        ]
        for text in cases:
            with self.subTest(text=text):
                self.assertIsNotNone(select_mac_awareness_tool(text), msg=text)
                reason = lexical_reject_reason(text)
                self.assertIsNotNone(reason, msg=text)
                self.assertIn("Mac status question", reason or "")

    def test_explicit_volume_commands_still_allowed(self) -> None:
        for text in ("Turn up the volume", "Sube el volumen", "Mute"):
            with self.subTest(text=text):
                self.assertIsNone(select_mac_awareness_tool(text))
                self.assertIsNone(lexical_reject_reason(text))

    def test_demote_volume_up_on_overheat_question(self) -> None:
        self.assertEqual(
            demote_action_on_status_question(
                "volume_up",
                "Is my Mac overheating right now? Can you check temperatures?",
            ),
            "unknown",
        )
        self.assertIsNone(
            demote_action_on_status_question("volume_up", "Turn up the volume")
        )


class ProcessRankingTests(unittest.TestCase):
    def test_process_rows_expose_ranked_by_cpu(self) -> None:
        rows = collect_processes(limit=3)
        by = {r["metric"]: r for r in rows}
        top = by["top_processes"]
        self.assertEqual(top.get("ranked_by"), "cpu_percent")
        self.assertEqual(top["status"], "ok")
        self.assertIsInstance(top["value"], list)
        if top["value"]:
            row = top["value"][0]
            for k in ("pid", "cpu_percent", "mem_percent", "command"):
                self.assertIn(k, row)


if __name__ == "__main__":
    unittest.main()
