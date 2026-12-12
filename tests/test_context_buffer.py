"""Unit tests for Phase 2A TemporalBuffer (FEAT 0001)."""

from __future__ import annotations

import logging
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context import ContextConfig, TemporalBuffer
from main import load_config


class _FakeClock:
    def __init__(self, start: float = 1_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TemporalBufferTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = _FakeClock()
        self.cfg = ContextConfig(
            enabled=True,
            retention_seconds=100.0,
            segment_gap_seconds=8.0,
            hard_gap_seconds=120.0,
            dedupe_seconds=1.5,
            max_fragments=10,
            max_chars=40,
        )
        self.buf = TemporalBuffer(self.cfg, clock=self.clock)

    def test_append_and_list(self) -> None:
        frag = self.buf.append("hello world", engine="whisper")
        self.assertIsNotNone(frag)
        assert frag is not None
        self.assertEqual(frag.text, "hello world")
        self.assertEqual(frag.engine, "whisper")
        self.assertEqual(frag.segment_id, 1)
        self.assertEqual(len(self.buf.list()), 1)

    def test_disabled_skips_append(self) -> None:
        self.buf.configure(ContextConfig(enabled=False))
        self.assertIsNone(self.buf.append("secret"))
        self.assertEqual(len(self.buf), 0)

    def test_empty_skipped(self) -> None:
        self.assertIsNone(self.buf.append("   "))
        self.assertEqual(len(self.buf), 0)

    def test_expire_drops_old(self) -> None:
        self.buf.append("old")
        self.clock.advance(101.0)
        self.buf.append("new")
        texts = [f.text for f in self.buf.list()]
        self.assertEqual(texts, ["new"])

    def test_clear(self) -> None:
        self.buf.append("a")
        self.buf.append("b")
        self.buf.clear()
        self.assertEqual(len(self.buf), 0)
        again = self.buf.append("c")
        assert again is not None
        self.assertEqual(again.segment_id, 1)

    def test_segment_boundary_on_gap(self) -> None:
        a = self.buf.append("one")
        self.clock.advance(3.0)
        b = self.buf.append("two")
        self.clock.advance(8.0)
        c = self.buf.append("three")
        assert a and b and c
        self.assertEqual(a.segment_id, 1)
        self.assertEqual(b.segment_id, 1)
        self.assertEqual(c.segment_id, 2)

    def test_dedupe_window(self) -> None:
        first = self.buf.append("Same Text")
        self.clock.advance(1.0)
        dup = self.buf.append("same text")
        self.clock.advance(1.0)  # total 2.0 > 1.5
        again = self.buf.append("same text")
        self.assertIsNotNone(first)
        self.assertIsNone(dup)
        self.assertIsNotNone(again)
        self.assertEqual(len(self.buf), 2)

    def test_max_fragments_drops_oldest(self) -> None:
        # Keep texts short so max_chars does not interfere.
        cfg = ContextConfig(
            enabled=True,
            retention_seconds=10_000,
            max_fragments=3,
            max_chars=10_000,
            dedupe_seconds=0.0,
            segment_gap_seconds=0.1,
        )
        buf = TemporalBuffer(cfg, clock=self.clock)
        for i in range(5):
            buf.append(f"f{i}")
            self.clock.advance(1.0)
        texts = [f.text for f in buf.list()]
        self.assertEqual(texts, ["f2", "f3", "f4"])

    def test_max_chars_drops_oldest(self) -> None:
        cfg = ContextConfig(
            enabled=True,
            retention_seconds=10_000,
            max_fragments=100,
            max_chars=10,
            dedupe_seconds=0.0,
            segment_gap_seconds=100.0,
        )
        buf = TemporalBuffer(cfg, clock=self.clock)
        buf.append("12345")  # 5
        self.clock.advance(1.0)
        buf.append("67890")  # 5 → total 10
        self.clock.advance(1.0)
        buf.append("ABC")  # 3 → need drop oldest → "67890"+"ABC"=8
        texts = [f.text for f in buf.list()]
        self.assertEqual(texts, ["67890", "ABC"])
        self.assertLessEqual(buf.total_chars(), 10)

    def test_thread_safe_append_vs_clear(self) -> None:
        cfg = ContextConfig(
            enabled=True,
            retention_seconds=10_000,
            max_fragments=10_000,
            max_chars=1_000_000,
            dedupe_seconds=0.0,
            segment_gap_seconds=10_000.0,
        )
        buf = TemporalBuffer(cfg, clock=self.clock)
        errors: list[BaseException] = []
        stop = threading.Event()

        def writer() -> None:
            try:
                n = 0
                while not stop.is_set() and n < 2000:
                    buf.append(f"msg-{n}")
                    n += 1
            except BaseException as exc:  # noqa: BLE001 — collect for main thread
                errors.append(exc)

        def clearer() -> None:
            try:
                for _ in range(200):
                    buf.clear()
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [
            threading.Thread(target=writer),
            threading.Thread(target=clearer),
            threading.Thread(target=writer),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        stop.set()
        self.assertEqual(errors, [])
        # API remains usable after contention.
        buf.clear()
        self.assertIsNotNone(buf.append("after"))
        self.assertEqual(len(buf), 1)

    def test_no_info_logs_fragment_text(self) -> None:
        records: list[logging.LogRecord] = []

        class _Capture(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                records.append(record)

        handler = _Capture()
        handler.setLevel(logging.DEBUG)
        logger = logging.getLogger("vega.context")
        prev = logger.level
        logger.setLevel(logging.DEBUG)
        logger.addHandler(handler)
        secret = "UNIQUE_SECRET_PHRASE_XYZ"
        try:
            self.buf.append(secret, engine="apple")
            self.buf.expire()
            self.buf.clear()
        finally:
            logger.removeHandler(handler)
            logger.setLevel(prev)

        for rec in records:
            msg = rec.getMessage()
            self.assertNotIn(secret, msg)
            if rec.levelno >= logging.INFO:
                self.assertNotIn("UNIQUE", msg)

    def test_config_toml_defaults(self) -> None:
        app = load_config(ROOT / "config.toml")
        raw = app.raw.get("context") or {}
        cfg = ContextConfig.from_mapping(raw)
        self.assertTrue(cfg.enabled)
        self.assertEqual(cfg.retention_seconds, 1800.0)
        self.assertEqual(cfg.segment_gap_seconds, 8.0)
        self.assertEqual(cfg.hard_gap_seconds, 120.0)
        self.assertEqual(cfg.dedupe_seconds, 1.5)
        self.assertGreater(cfg.max_fragments, 0)
        self.assertGreater(cfg.max_chars, 0)
        self.assertEqual(cfg.min_fragments, 5)
        self.assertEqual(cfg.target_context_chars, 3200)
        self.assertEqual(cfg.max_initial_context_chars, 5600)
        self.assertEqual(cfg.estimated_chars_per_token, 4)


if __name__ == "__main__":
    unittest.main()
