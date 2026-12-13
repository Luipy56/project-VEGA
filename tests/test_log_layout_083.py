"""Daily / component logging (0.0.83). Synthetic events only."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zipfile import ZipFile

from listen import logging_util as lu
from listen.logging_util import (
    day_dir,
    enforce_retention,
    file_for_component,
    log_dir,
    log_event,
    rotate_file,
    run_id,
    sanitize_fields,
    set_log_clock,
)


class LogLayoutTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._prev = os.environ.get("VEGA_LOG_DIR")
        os.environ["VEGA_LOG_DIR"] = str(self.root)
        os.environ["VEGA_TEST_MODE"] = "1"
        set_log_clock(None)

    def tearDown(self) -> None:
        set_log_clock(None)
        if self._prev is None:
            os.environ.pop("VEGA_LOG_DIR", None)
        else:
            os.environ["VEGA_LOG_DIR"] = self._prev
        self._tmp.cleanup()

    def test_component_files(self) -> None:
        self.assertEqual(file_for_component("ui"), "ui.jsonl")
        self.assertEqual(file_for_component("vema"), "vema.jsonl")
        self.assertEqual(file_for_component("pydantic_ai"), "agent.jsonl")
        self.assertEqual(file_for_component("always"), "voice.jsonl")
        self.assertEqual(file_for_component("laya"), "routing.jsonl")

    def test_daily_component_routing(self) -> None:
        fixed = datetime(2026, 12, 13, 15, 0, tzinfo=timezone(timedelta(hours=1)))
        set_log_clock(lambda: fixed)
        log_event("ui", "submit.done", request_id="r1")
        log_event("vema", "vema.request.finished", maestro_request_id="req_x")
        day = self.root / "2026-12-13"
        self.assertTrue((day / "ui.jsonl").is_file())
        self.assertTrue((day / "vema.jsonl").is_file())
        ui_line = json.loads((day / "ui.jsonl").read_text().splitlines()[0])
        self.assertEqual(ui_line["event"], "submit.done")
        self.assertIn("run_id", ui_line)
        self.assertTrue(ui_line["ts"].endswith("+01:00") or "+" in ui_line["ts"] or ui_line["ts"].endswith("Z"))

    def test_midnight_rollover(self) -> None:
        box = {"t": datetime(2026, 12, 13, 23, 59, tzinfo=timezone(timedelta(hours=1)))}
        set_log_clock(lambda: box["t"])
        log_event("app", "before")
        box["t"] = datetime(2026, 12, 14, 0, 1, tzinfo=timezone(timedelta(hours=1)))
        log_event("app", "after")
        self.assertTrue((self.root / "2026-12-13" / "app.jsonl").is_file())
        self.assertTrue((self.root / "2026-12-14" / "app.jsonl").is_file())

    def test_size_rotation(self) -> None:
        p = self.root / "agent.jsonl"
        p.write_bytes(b"x" * 1000)
        rotate_file(p, max_bytes=100, keep=8)
        self.assertTrue((self.root / "agent.jsonl.1").is_file())
        self.assertEqual(p.stat().st_size, 0)

    def test_retention_drops_old_days(self) -> None:
        old = self.root / "2026-01-01"
        old.mkdir()
        (old / "app.jsonl").write_text("{}\n", encoding="utf-8")
        new = self.root / "2026-12-13"
        new.mkdir()
        (new / "app.jsonl").write_text("{}\n", encoding="utf-8")
        set_log_clock(
            lambda: datetime(2026, 12, 13, 12, 0, tzinfo=timezone(timedelta(hours=1)))
        )
        enforce_retention(self.root, days=14)
        self.assertFalse(old.exists() or (old / "app.jsonl").exists())
        self.assertTrue((new / "app.jsonl").is_file())

    def test_concurrent_json_lines(self) -> None:
        def worker(n: int) -> None:
            for i in range(20):
                log_event("ui", "probe", n=n, i=i)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        files = list(self.root.rglob("ui.jsonl"))
        self.assertTrue(files)
        lines = files[0].read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 80)
        for line in lines:
            json.loads(line)

    def test_redaction(self) -> None:
        cleaned = sanitize_fields({"token": "secret-value", "prompt": "hello world"})
        self.assertEqual(cleaned.get("token"), "[redacted]")
        self.assertEqual(cleaned.get("prompt_len"), 11)
        self.assertNotIn("prompt", cleaned)

    def test_log_event_redacts_token(self) -> None:
        log_event("vema", "probe", token="abc123secret", request_id="req_1")
        path = next(self.root.rglob("vema.jsonl"))
        obj = json.loads(path.read_text().splitlines()[0])
        self.assertEqual(obj.get("token"), "[redacted]")
        self.assertEqual(obj.get("request_id"), "req_1")

    def test_test_isolation_uses_env_dir(self) -> None:
        self.assertEqual(log_dir(), self.root)
        log_event("test", "isolated")
        files = list(self.root.rglob("app.jsonl"))
        self.assertTrue(files)
        self.assertIn("isolated", files[0].read_text(encoding="utf-8"))

    def test_logging_failure_does_not_raise(self) -> None:
        os.environ["VEGA_LOG_DIR"] = "/proc/does-not-exist-vega-log"
        log_event("app", "should-not-crash")

    def test_collect_filters_and_rotations(self) -> None:
        from scripts.collect_logs import collect

        day = self.root / "2026-12-13"
        day.mkdir()
        t0 = datetime(2026, 12, 13, 10, 0, tzinfo=timezone(timedelta(hours=1)))
        t1 = datetime(2026, 12, 13, 10, 5, tzinfo=timezone(timedelta(hours=1)))
        t_old = datetime(2026, 12, 13, 8, 0, tzinfo=timezone(timedelta(hours=1)))
        (day / "agent.jsonl").write_text(
            json.dumps({"ts": t0.isoformat(), "event": "a", "token": "nope"}) + "\n",
            encoding="utf-8",
        )
        (day / "agent.jsonl.1").write_text(
            json.dumps({"ts": t1.isoformat(), "event": "b"}) + "\n",
            encoding="utf-8",
        )
        (day / "agent.jsonl").write_text(
            json.dumps({"ts": t0.isoformat(), "event": "a", "token": "nope"}) + "\n"
            + json.dumps({"ts": t_old.isoformat(), "event": "skip"}) + "\n",
            encoding="utf-8",
        )
        start = datetime(2026, 12, 13, 9, 50, tzinfo=timezone(timedelta(hours=1)))
        end = datetime(2026, 12, 13, 10, 10, tzinfo=timezone(timedelta(hours=1)))
        result = collect(self.root, start, end, ["agent"])
        blob = "\n".join(sum(result["files"].values(), []))
        self.assertIn('"event": "a"', blob)
        self.assertIn('"event": "b"', blob)
        self.assertNotIn("nope", blob)
        self.assertNotIn('"event": "skip"', blob)

    def test_collect_zip_manifest(self) -> None:
        import scripts.collect_logs as cl

        day = self.root / "2026-12-13"
        day.mkdir()
        ts = datetime(2026, 12, 13, 12, 0, tzinfo=timezone(timedelta(hours=1)))
        (day / "vema.jsonl").write_text(
            json.dumps({"ts": ts.isoformat(), "event": "vema.request.finished"}) + "\n",
            encoding="utf-8",
        )
        zpath = self.root / "out.zip"
        rc = cl.main(
            [
                "--date",
                "2026-12-13",
                "--components",
                "vema",
                "--log-dir",
                str(self.root),
                "--output",
                str(zpath),
            ]
        )
        self.assertEqual(rc, 0)
        with ZipFile(zpath) as zf:
            self.assertIn("manifest.json", zf.namelist())
            man = json.loads(zf.read("manifest.json"))
            self.assertIn("version", man)


if __name__ == "__main__":
    unittest.main()
