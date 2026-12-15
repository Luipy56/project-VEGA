"""Unit tests: Always Listening finals → TemporalBuffer (FEAT 0002 / 1404)."""

from __future__ import annotations

import logging
import unittest
from unittest import mock

from context import ContextConfig, TemporalBuffer
from listen.listening_gate import reset_listening_gate_for_tests
from listen.manager import AlwaysListenManager


class ListenBufferWireTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_listening_gate_for_tests()
        self.clock = {"t": 1_000.0}

        def _now() -> float:
            return self.clock["t"]

        self.cfg = ContextConfig(
            enabled=True,
            retention_seconds=1800.0,
            segment_gap_seconds=8.0,
            hard_gap_seconds=120.0,
            dedupe_seconds=1.5,
            max_fragments=50,
            max_chars=10_000,
        )
        self.buf = TemporalBuffer(self.cfg, clock=_now)
        self.commands: list[str] = []
        self.mgr = AlwaysListenManager(
            engine="apple",
            min_chars=2,
            cooldown_seconds=0.0,
            on_command=lambda cmd: self.commands.append(cmd),
            context_buffer=self.buf,
        )
        self.mgr.enabled = True
        self.mgr.phase = "listening"

    def _final(self, text: str, *, et: str = "final", engine: str = "apple") -> None:
        self.mgr._on_event({"type": et, "text": text, "engine": engine})

    def test_disabled_buffer_does_not_grow(self) -> None:
        self.buf.configure(ContextConfig(enabled=False, dedupe_seconds=1.5))
        self._final("hello without wake")
        self.assertEqual(len(self.buf), 0)
        self.assertEqual(self.commands, [])

    def test_enabled_records_non_wake_final(self) -> None:
        self._final("talking about the project plan")
        frags = self.buf.list()
        self.assertEqual(len(frags), 1)
        self.assertEqual(frags[0].text, "talking about the project plan")
        self.assertEqual(frags[0].engine, "apple")
        self.assertEqual(self.commands, [])

    def test_partials_never_recorded(self) -> None:
        self.mgr._on_event(
            {"type": "partial", "text": "partial only text", "engine": "apple"}
        )
        self.assertEqual(len(self.buf), 0)
        self.assertEqual(self.mgr.last_text, "partial only text")

    def test_endpoint_recorded_like_final(self) -> None:
        self._final("endpoint utterance", et="endpoint")
        self.assertEqual(len(self.buf), 1)
        self.assertEqual(self.buf.list()[0].text, "endpoint utterance")

    def test_wake_final_recorded_but_command_is_stripped(self) -> None:
        self._final("VEGA open chrome")
        frags = self.buf.list()
        self.assertEqual(len(frags), 1)
        self.assertEqual(frags[0].text, "VEGA open chrome")
        self.assertEqual(self.commands, ["open chrome"])

    def test_engine_field_stamped_whisper(self) -> None:
        self.mgr.engine = "whisper"
        self._final("whisper final line", engine="whisper_vad")
        self.assertEqual(self.buf.list()[0].engine, "whisper")

    def test_cross_engine_event_ignored_no_double_append(self) -> None:
        self._final("same utterance", engine="apple")
        # Stale whisper event while apple is active must not append again.
        self.mgr._on_event(
            {"type": "final", "text": "same utterance", "engine": "whisper_vad"}
        )
        self.assertEqual(len(self.buf), 1)

    def test_dedupe_window_honors_rapid_apple_finals(self) -> None:
        self._final("repeat me")
        self.clock["t"] += 0.5
        self._final("repeat me")
        self.assertEqual(len(self.buf), 1)
        self.clock["t"] += 2.0
        self._final("repeat me")
        self.assertEqual(len(self.buf), 2)

    def test_no_buffer_attached_is_safe(self) -> None:
        mgr = AlwaysListenManager(engine="apple", context_buffer=None)
        mgr.enabled = True
        mgr._on_event({"type": "final", "text": "orphan final", "engine": "apple"})
        self.assertEqual(mgr.last_text, "orphan final")

    def test_append_failure_does_not_break_wake(self) -> None:
        bad = mock.Mock()
        bad.append.side_effect = RuntimeError("boom")
        mgr = AlwaysListenManager(
            engine="apple",
            min_chars=2,
            cooldown_seconds=0.0,
            on_command=lambda cmd: self.commands.append(cmd),
            context_buffer=bad,
        )
        mgr.enabled = True
        mgr._on_event({"type": "final", "text": "VEGA volume up", "engine": "apple"})
        self.assertEqual(self.commands, ["volume up"])

    def test_no_info_logs_fragment_text(self) -> None:
        secret = "SUPER_SECRET_FRAGMENT_XYZ"
        with self.assertLogs("vega.context", level="DEBUG") as cm:
            self._final(secret)
            # Force at least one debug line from append.
            logging.getLogger("vega.context").debug("probe")
        joined = "\n".join(cm.output)
        self.assertNotIn(secret, joined)
        info_logger = logging.getLogger("vega.context")
        with self.assertLogs(info_logger, level="INFO") as info_cm:
            info_logger.info("safe status only")
            self._final("another secret should stay off INFO")
        for line in info_cm.output:
            self.assertNotIn("another secret", line)
            self.assertNotIn(secret, line)


if __name__ == "__main__":
    unittest.main()
