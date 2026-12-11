#!/usr/bin/env python3
"""tests/test_laya_guards.py"""
from __future__ import annotations

import unittest

from decision import apply_score_temperature
from guards import has_new_window_cue, remap_new_window_without_cue


class LayaGuardTests(unittest.TestCase):
    def test_new_window_cue_en_es(self) -> None:
        self.assertTrue(has_new_window_cue("Open a new Chrome window"))
        self.assertTrue(has_new_window_cue("Abre otra ventana de Terminal"))
        self.assertFalse(has_new_window_cue("Open Chrome"))
        self.assertFalse(has_new_window_cue("Focus Chrome please"))

    def test_remap_demotes_without_cue(self) -> None:
        self.assertEqual(
            remap_new_window_without_cue("chrome_new_window", "Switch to Chrome"),
            "chrome_open",
        )
        self.assertEqual(
            remap_new_window_without_cue("terminal_new_window", "I need Terminal"),
            "terminal_open",
        )
        self.assertEqual(
            remap_new_window_without_cue("chrome_new_window", "asdfgh"),
            "unknown",
        )
        self.assertIsNone(
            remap_new_window_without_cue("chrome_new_window", "Open a new Chrome window")
        )

    def test_temperature_preserves_argmax(self) -> None:
        probs = {"a": 0.55, "b": 0.30, "c": 0.15}
        scaled = apply_score_temperature(probs, 0.7)
        self.assertEqual(max(scaled, key=scaled.get), "a")
        self.assertGreater(scaled["a"], probs["a"])


if __name__ == "__main__":
    unittest.main()
