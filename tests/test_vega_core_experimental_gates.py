#!/usr/bin/env python3
"""Offline regression for Core speech segmentation + backend gates."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class SegmentTests(unittest.TestCase):
    def test_long_answer_splits(self) -> None:
        from context.speech_segment import segment_speech

        text = (
            "Your Mac has about thirty six gigabytes of memory available right now. "
            "Pressure is normal and used percent is near fifty. "
            "I can check processes next if you want more detail about memory hogs."
        )
        # 418-ish class: ensure not a single chunk when over max
        long = text + " " + text
        parts = segment_speech(long, max_chars=180, short_first_max=80)
        self.assertGreater(len(parts), 1)
        self.assertLessEqual(len(parts[0]), 80)
        self.assertTrue(all(len(p) <= 200 for p in parts))

    def test_short_unchanged(self) -> None:
        from context.speech_segment import segment_speech

        parts = segment_speech("Hello.")
        self.assertEqual(parts, ["Hello."])


class BackendGateTests(unittest.TestCase):
    def test_backend_name_env(self) -> None:
        os.environ["VEGA_AGENT_BACKEND"] = "vega_core"
        from context.agent_local_client import agent_backend_name

        self.assertEqual(agent_backend_name({"agent": {"backend": "pydantic_ai"}}), "vega_core")

    def test_core_import(self) -> None:
        from context.vega_core_backend import core_import_ok

        ok, detail = core_import_ok()
        self.assertTrue(ok, detail)


if __name__ == "__main__":
    raise SystemExit(unittest.main())
