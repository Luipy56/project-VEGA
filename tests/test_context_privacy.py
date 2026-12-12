"""Unit tests for Phase 2A context privacy settings (FEAT 0004)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]

from context import ContextConfig, TemporalBuffer  # noqa: E402
from context.config_io import (  # noqa: E402
    clamp_retention_minutes,
    minutes_to_seconds,
    seconds_to_minutes,
    update_context_toml,
)
from main import load_config  # noqa: E402
from ui import VegaApi  # noqa: E402


_MINIMAL_TOML = """\
[ollaya]
base_url = "http://127.0.0.1:11435"
model = "laya:multilingual"

[context]
enabled = false
retention_seconds = 1800
segment_gap_seconds = 8
hard_gap_seconds = 120
dedupe_seconds = 1.5
max_fragments = 500
max_chars = 80000
"""


class ContextConfigIoTests(unittest.TestCase):
    def test_clamp_and_minutes_roundtrip(self) -> None:
        self.assertEqual(clamp_retention_minutes(0), 1)
        self.assertEqual(clamp_retention_minutes(999), 120)
        self.assertEqual(minutes_to_seconds(30), 1800.0)
        self.assertEqual(seconds_to_minutes(1800), 30)

    def test_update_context_toml_enabled_and_retention(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(_MINIMAL_TOML, encoding="utf-8")
            update_context_toml(path, enabled=True, retention_seconds=900)
            text = path.read_text(encoding="utf-8")
            self.assertRegex(text, r"(?m)^enabled\s*=\s*true\s*$")
            self.assertRegex(text, r"(?m)^retention_seconds\s*=\s*900\s*$")
            # Other [context] keys preserved
            self.assertIn("hard_gap_seconds = 120", text)


class ContextPrivacyApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.cfg_path = Path(self._tmpdir.name) / "config.toml"
        self.cfg_path.write_text(_MINIMAL_TOML, encoding="utf-8")
        self.buf = TemporalBuffer(
            ContextConfig(enabled=False, retention_seconds=1800.0),
            clock=lambda: 1_000.0,
        )
        service = MagicMock()
        service.config = load_config(ROOT / "config.toml")
        speech = MagicMock()
        always = MagicMock()
        self.api = VegaApi(
            service,
            speech,
            always,
            {},
            context_buffer=self.buf,
            config_path=self.cfg_path,
        )

    def test_default_off(self) -> None:
        snap = self.api.get_context_settings()
        self.assertFalse(snap["enabled"])
        self.assertEqual(snap["retention_minutes"], 30)
        self.assertEqual(snap["fragment_count"], 0)

    def test_clear_empties_buffer(self) -> None:
        from context.orchestrate import (  # noqa: WPS433
            clear_orchestration_conversation,
            list_vega_turns,
            record_vega_turn,
        )

        clear_orchestration_conversation()
        self.buf.configure(ContextConfig(enabled=True, retention_seconds=1800.0))
        self.assertIsNotNone(self.buf.append("hello room", engine="test"))
        self.assertEqual(len(self.buf), 1)
        record_vega_turn("prior ask", "prior answer")
        self.assertEqual(len(list_vega_turns()), 1)
        out = self.api.clear_context()
        self.assertEqual(len(self.buf), 0)
        self.assertEqual(out["fragment_count"], 0)
        self.assertEqual(list_vega_turns(), [])

    def test_disable_clears_immediately(self) -> None:
        self.api.set_context_enabled(True)
        self.assertTrue(self.buf.config.enabled)
        self.assertIsNotNone(self.buf.append("secret talk", engine="test"))
        self.assertEqual(len(self.buf), 1)
        out = self.api.set_context_enabled(False)
        self.assertFalse(out["enabled"])
        self.assertEqual(len(self.buf), 0)
        text = self.cfg_path.read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^enabled\s*=\s*false\s*$")

    def test_retention_minutes_persists(self) -> None:
        out = self.api.set_context_retention_minutes(15)
        self.assertEqual(out["retention_minutes"], 15)
        self.assertEqual(self.buf.config.retention_seconds, 900.0)
        text = self.cfg_path.read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^retention_seconds\s*=\s*900\s*$")


class ContextPrivacyUiAssetsTests(unittest.TestCase):
    def test_settings_copy_en_and_es(self) -> None:
        html = (ROOT / "ui_assets" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="context-enabled"', html)
        self.assertIn('id="context-clear-btn"', html)
        self.assertIn("other people in the room", html)
        self.assertIn("otras personas en la habitación", html)
        js = (ROOT / "ui_assets" / "app.js").read_text(encoding="utf-8")
        self.assertIn("set_context_enabled", js)
        self.assertIn("clear_context", js)
        self.assertIn("applyContextLocaleCopy", js)
        ui = (ROOT / "ui.py").read_text(encoding="utf-8")
        self.assertIn("set_context_enabled", ui)
        self.assertIn("clear_context", ui)
        self.assertIn("if not want:", ui)


if __name__ == "__main__":
    unittest.main()
