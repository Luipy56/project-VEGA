"""Recovery / error classification for Always Listening."""

from __future__ import annotations

import unittest
from unittest import mock

from listen.manager import AlwaysListenManager


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.mgr = AlwaysListenManager()
        self.mgr._listener = mock.Mock()
        self.mgr._listener.pid = 1234
        self.mgr._listener.available = True
        self.mgr._listener.start = mock.Mock()
        self.mgr._listener.stop = mock.Mock()
        self.mgr._listener.shutdown = mock.Mock()

    def test_intentional_301_does_not_disable(self):
        self.mgr.enabled = True
        self.mgr.phase = "listening"
        self.mgr._on_event(
            {
                "type": "error",
                "intentional": True,
                "recoverable": True,
                "domain": "kLSRErrorDomain",
                "code": 301,
                "message": "recognition error kLSRErrorDomain 301: Recognition request was canceled",
            }
        )
        self.assertTrue(self.mgr.enabled)

    def test_unexpected_301_keeps_enabled(self):
        self.mgr.enabled = True
        self.mgr.phase = "listening"
        self.mgr._on_event(
            {
                "type": "error",
                "intentional": False,
                "recoverable": True,
                "domain": "kLSRErrorDomain",
                "code": 301,
                "message": "recognition error kLSRErrorDomain 301: Recognition request was canceled",
            }
        )
        self.assertTrue(self.mgr.enabled)
        self.assertEqual(self.mgr.phase, "recovering")

    def test_1110_classified_recoverable(self):
        self.assertTrue(
            self.mgr._is_recoverable_event(
                {
                    "domain": "kAFAssistantErrorDomain",
                    "code": 1110,
                    "message": "no speech",
                }
            )
        )

    def test_permission_denied_fatal(self):
        self.assertTrue(self.mgr._is_fatal("Microphone permission denied for vega-listener"))
        self.assertFalse(
            self.mgr._is_recoverable_event(
                {"recoverable": False, "message": "Microphone permission denied for vega-listener"}
            )
        )

    def test_disable_cancels_recovery(self):
        self.mgr.enabled = True
        self.mgr._schedule_recovery(reason="test")
        self.assertIsNotNone(self.mgr._recover_timer)
        self.mgr.set_enabled(False)
        self.assertFalse(self.mgr.enabled)
        self.assertEqual(self.mgr.phase, "disabled")


class LoggingUtilTests(unittest.TestCase):
    def test_log_event_writes_jsonl(self):
        import json
        from listen.logging_util import day_dir, log_event

        log_event("test", "unit.probe", level="DEBUG", probe=True)
        path = day_dir() / "app.jsonl"
        self.assertTrue(path.is_file())
        last = path.read_text(encoding="utf-8").strip().splitlines()[-1]
        obj = json.loads(last)
        self.assertEqual(obj["event"], "unit.probe")
        self.assertEqual(obj["component"], "test")


if __name__ == "__main__":
    unittest.main()
