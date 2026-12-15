"""Release dumps must preserve Qwen3-TTS local enablement."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path


class ReleaseLocalTtsTests(unittest.TestCase):
    def test_copy_script_requires_qwen3_enabled(self) -> None:
        root = Path(__file__).resolve().parents[1]
        script = root / "scripts" / "copy_release_local_config.sh"
        self.assertTrue(script.is_file())
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src"
            dest = Path(td) / "dest"
            src.mkdir()
            dest.mkdir()
            (src / "config.local.toml").write_text(
                "[tts]\nenabled = true\n\n[tts_qwen3]\nenabled = false\n",
                encoding="utf-8",
            )
            (src / "assets" / "tts-refs").mkdir(parents=True)
            r = subprocess.run(
                ["bash", str(script), str(src), str(dest)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("enabled", (r.stderr + r.stdout).casefold())

    def test_copy_script_succeeds_when_qwen3_enabled(self) -> None:
        root = Path(__file__).resolve().parents[1]
        script = root / "scripts" / "copy_release_local_config.sh"
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src"
            dest = Path(td) / "dest"
            src.mkdir()
            dest.mkdir()
            (src / "config.local.toml").write_text(
                "[tts]\nenabled = true\n\n[tts_qwen3]\nenabled = true\n"
                'ref_audio = "~/Library/Caches/vega-voice-lab/refs/excerpt_01b_v1.wav"\n',
                encoding="utf-8",
            )
            (src / "assets" / "tts-refs").mkdir(parents=True)
            r = subprocess.run(
                ["bash", str(script), str(src), str(dest)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            copied = (dest / "config.local.toml").read_text(encoding="utf-8")
            self.assertIn("enabled = true", copied)

    def test_effective_config_enables_qwen3_from_local(self) -> None:
        from context.tts_qwen3 import qwen3_enabled

        self.assertTrue(qwen3_enabled({"tts_qwen3": {"enabled": True}}))
        self.assertFalse(qwen3_enabled({"tts_qwen3": {"enabled": False}}))


if __name__ == "__main__":
    unittest.main()
