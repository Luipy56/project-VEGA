#!/usr/bin/env python3
"""Mac tool routing + host preflight tests for VEGA 0.0.118."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from context.mac_tool_routing import (
    select_mac_awareness_tool,
    summarize_mac_tool_for_speech,
)


class MacToolRoutingTests(unittest.TestCase):
    def test_select_ram_process_thermal_capabilities(self) -> None:
        self.assertEqual(
            select_mac_awareness_tool("How much RAM is free on my Mac?"),
            "mac_system_status",
        )
        self.assertEqual(
            select_mac_awareness_tool("List top processes on my Mac"),
            "mac_list_processes",
        )
        self.assertEqual(
            select_mac_awareness_tool("Is my Mac overheating?"),
            "mac_system_status",
        )
        self.assertEqual(
            select_mac_awareness_tool("What can you do?"),
            "list_vega_capabilities",
        )
        self.assertIsNone(select_mac_awareness_tool("What is Docker?"))

    def test_summary_never_invents_cpu_temp(self) -> None:
        payload = {
            "sections": {
                "memory": [
                    {
                        "metric": "mem_free_bytes",
                        "value": 8 * 1024**3,
                        "status": "ok",
                    }
                ],
                "load": [{"metric": "load_1m", "value": 1.2, "status": "ok"}],
                "thermal": [
                    {
                        "metric": "cpu_temperature_celsius",
                        "value": None,
                        "status": "unavailable",
                    }
                ],
            }
        }
        text = summarize_mac_tool_for_speech("mac_system_status", payload)
        self.assertTrue("GB" in text or "GiB" in text, msg=text)
        self.assertIn("unavailable", text.casefold())
        self.assertNotRegex(text, r"\b\d+(\.\d+)?\s*°?\s*C\b")


class MacToolPreflightOrchestrationTests(unittest.TestCase):
    def test_stream_mac_query_records_tool(self) -> None:
        from main import load_config
        from context.pydantic_ai_backend import orchestrate_pydantic_ai_query

        cfg = dict(load_config().raw)
        # Unit test must not exercise real TTS (Qwen3 / RVC / Apple say).
        # Real voice coverage lives in tests/test_tts_qwen3_smoke_121.py.
        tts = dict(cfg.get("tts") or {})
        tts["enabled"] = False
        cfg["tts"] = tts
        buf = SimpleNamespace()
        result = orchestrate_pydantic_ai_query(
            buf,
            "List top processes on my Mac",
            prompt_config=cfg,
            stream=True,  # production default; host forces sync for Mac asks
        )
        tools = (result.raw or {}).get("tool_log") or []
        names = [t[0] for t in tools]
        self.assertIn("mac_list_processes", names)
        self.assertTrue(result.ok, msg=result.reason)
        self.assertTrue((result.text or "").strip())
        low = (result.text or "").casefold()
        self.assertFalse(low.strip() in {"i'll check the top processes on your mac for you."})


if __name__ == "__main__":
    unittest.main()
