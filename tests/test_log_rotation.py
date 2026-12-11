"""Log rotation / disk budget for project-VEGA."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from listen.logging_util import enforce_dir_budget, rotate_file


class LogRotationTests(unittest.TestCase):
    def test_rotate_creates_numbered_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "vega.log"
            p.write_bytes(b"x" * 1000)
            rotate_file(p, max_bytes=100, keep=3)
            self.assertTrue(p.is_file())
            self.assertEqual(p.stat().st_size, 0)
            self.assertTrue((Path(tmp) / "vega.log.1").is_file())
            self.assertEqual((Path(tmp) / "vega.log.1").stat().st_size, 1000)

    def test_rotate_respects_keep(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "vega.log"
            for i in range(5):
                p.write_bytes(f"gen{i}".encode() * 200)
                rotate_file(p, max_bytes=10, keep=2)
            names = sorted(x.name for x in Path(tmp).iterdir())
            self.assertIn("vega.log", names)
            self.assertIn("vega.log.1", names)
            self.assertIn("vega.log.2", names)
            self.assertNotIn("vega.log.3", names)

    def test_dir_budget_deletes_rotations(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "vega.log").write_bytes(b"a" * 100)
            (d / "vega.log.1").write_bytes(b"b" * 500)
            (d / "vega-listener.log.1").write_bytes(b"c" * 500)
            enforce_dir_budget(d, max_bytes=200)
            total = sum(p.stat().st_size for p in d.iterdir() if p.is_file())
            self.assertLessEqual(total, 200)


if __name__ == "__main__":
    unittest.main()
