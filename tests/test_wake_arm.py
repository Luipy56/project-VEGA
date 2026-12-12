"""Apple split-session wake arm → follow-through auto-dispatch."""

from __future__ import annotations

import time
import unittest

from listen.manager import AlwaysListenManager


class WakeArmTests(unittest.TestCase):
    def setUp(self) -> None:
        self.commands: list[str] = []
        self.mgr = AlwaysListenManager(
            engine="apple",
            min_chars=2,
            cooldown_seconds=0.0,
            on_command=lambda cmd: self.commands.append(cmd),
        )
        self.mgr.enabled = True
        self.mgr.phase = "listening"
        self.mgr.arm_seconds = 2.75

    def _final(self, text: str) -> None:
        self.mgr._on_event({"type": "final", "text": text, "engine": "apple"})

    def test_wake_only_arms_without_dispatch(self) -> None:
        self._final("VEGA")
        self.assertEqual(self.commands, [])
        self.assertTrue(self.mgr._wake_is_armed())

    def test_armed_follow_through_dispatches(self) -> None:
        self._final("VEGA")
        self.assertEqual(self.commands, [])
        self._final("quién eres")
        for _ in range(50):
            if self.commands:
                break
            time.sleep(0.01)
        self.assertEqual(self.commands, ["quién eres"])

    def test_unarmed_ambient_does_not_dispatch(self) -> None:
        self._final("quién eres")
        time.sleep(0.05)
        self.assertEqual(self.commands, [])

    def test_full_wake_still_dispatches_once(self) -> None:
        self._final("VEGA, abre Chrome")
        for _ in range(50):
            if self.commands:
                break
            time.sleep(0.01)
        self.assertEqual(self.commands, ["abre Chrome"])


if __name__ == "__main__":
    unittest.main()
