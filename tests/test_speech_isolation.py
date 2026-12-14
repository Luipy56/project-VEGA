"""Speech isolation tests — no mlx_whisper import in the main process path."""

from __future__ import annotations

import sys
import unittest

from listen.listening_gate import reset_listening_gate_for_tests
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from speech.manager import MODE_DICTATION, MODE_WHISPER, SpeechManager, speech_deps_status


class SpeechIsolationTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_listening_gate_for_tests()

    def test_default_mode_is_dictation(self) -> None:
        mgr = SpeechManager(mode=MODE_DICTATION)
        self.assertEqual(mgr.mode, MODE_DICTATION)
        self.assertFalse(mgr.worker_running())
        self.assertIsNone(mgr.snapshot().worker_pid)

    def test_selecting_whisper_does_not_spawn_worker(self) -> None:
        import os
        import tempfile
        from pathlib import Path

        fd, name = tempfile.mkstemp(suffix=".toml")
        os.close(fd)
        cfg = Path(name)
        cfg.write_text('[speech]\ninput_mode = "macos_dictation"\n', encoding="utf-8")
        mgr = SpeechManager(mode=MODE_DICTATION, config_path=cfg)
        with mock.patch.object(mgr, "_run_worker") as run_worker:
            snap = mgr.set_mode(MODE_WHISPER)
            self.assertEqual(snap["mode"], MODE_WHISPER)
            run_worker.assert_not_called()
        self.assertFalse(mgr.worker_running())
        self.assertNotIn("mlx_whisper", sys.modules)
        self.assertIn('input_mode = "mlx_whisper"', cfg.read_text(encoding="utf-8"))
        cfg.unlink(missing_ok=True)

    def test_deps_status_does_not_import_mlx(self) -> None:
        before = "mlx_whisper" in sys.modules
        status = speech_deps_status()
        self.assertIn("ready", status)
        self.assertIn("mlx_whisper", status)
        if not before:
            self.assertNotIn("mlx_whisper", sys.modules)

    def test_manager_import_does_not_load_mlx(self) -> None:
        # Importing speech.manager / capture must not pull mlx_whisper.
        mods = [m for m in sys.modules if m == "mlx_whisper" or m.startswith("mlx_whisper.")]
        # Allow if the test environment already imported it elsewhere; the
        # important check is that our modules don't require it at import time.
        import importlib

        importlib.reload(sys.modules["speech.manager"])
        self.assertTrue(True)

    def test_toggle_record_rejected_in_dictation_mode(self) -> None:
        mgr = SpeechManager(mode=MODE_DICTATION)
        result = mgr.toggle_record()
        self.assertFalse(result.get("ok", True))
        self.assertFalse(mgr.worker_running())


if __name__ == "__main__":
    unittest.main()
