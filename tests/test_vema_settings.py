"""Unit tests for Phase 2C VEMA Settings (FEAT 2105)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]

from context.config_io import update_context_toml, update_vema_toml  # noqa: E402
from main import load_config  # noqa: E402
from ui import VegaApi  # noqa: E402


_MINIMAL_TOML = """\
[ollaya]
base_url = "http://127.0.0.1:11435"
model = "laya:multilingual"

[context]
enabled = false
retention_seconds = 1800
ollama_model = "qwen2.5:3b"

[vema]
enabled = false
transport = "stub"
dry_run = false
ollama_model = ""
"""


class VemaConfigIoTests(unittest.TestCase):
    def test_update_vema_toml_does_not_touch_context_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(_MINIMAL_TOML, encoding="utf-8")
            update_vema_toml(path, enabled=True, dry_run=True, ollama_model="tiny:test")
            text = path.read_text(encoding="utf-8")
            # [context] enabled stays false; [vema] enabled becomes true
            self.assertRegex(
                text,
                r"(?ms)\[context\].*?^enabled\s*=\s*false\s*$",
            )
            self.assertRegex(
                text,
                r"(?ms)\[vema\].*?^enabled\s*=\s*true\s*$",
            )
            self.assertRegex(text, r"(?m)^dry_run\s*=\s*true\s*$")
            self.assertRegex(text, r'(?m)^ollama_model\s*=\s*"tiny:test"\s*$')
            self.assertIn('transport = "stub"', text)

    def test_update_context_toml_leaves_vema_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(_MINIMAL_TOML, encoding="utf-8")
            update_context_toml(path, enabled=True)
            text = path.read_text(encoding="utf-8")
            self.assertRegex(
                text,
                r"(?ms)\[context\].*?^enabled\s*=\s*true\s*$",
            )
            self.assertRegex(
                text,
                r"(?ms)\[vema\].*?^enabled\s*=\s*false\s*$",
            )


class VemaSettingsApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.cfg_path = Path(self._tmpdir.name) / "config.toml"
        self.cfg_path.write_text(_MINIMAL_TOML, encoding="utf-8")
        service = MagicMock()
        service.config = load_config(self.cfg_path)
        service._maestro_client = object()
        service._vema_sanitize_client = object()
        speech = MagicMock()
        always = MagicMock()
        self.api = VegaApi(
            service,
            speech,
            always,
            {},
            config_path=self.cfg_path,
        )

    def test_defaults_off(self) -> None:
        snap = self.api.get_vema_settings()
        self.assertFalse(snap["enabled"])
        self.assertFalse(snap["dry_run"])
        self.assertEqual(snap["ollama_model"], "")
        self.assertEqual(snap["transport"], "stub")

    def test_enable_dry_run_model_round_trip(self) -> None:
        out = self.api.set_vema_enabled(True)
        self.assertTrue(out["enabled"])
        out = self.api.set_vema_dry_run(True)
        self.assertTrue(out["dry_run"])
        out = self.api.set_vema_ollama_model("  llama-test:1b  ")
        self.assertEqual(out["ollama_model"], "llama-test:1b")
        self.assertEqual(out["transport"], "stub")

        text = self.cfg_path.read_text(encoding="utf-8")
        self.assertRegex(text, r"(?ms)\[vema\].*?^enabled\s*=\s*true\s*$")
        self.assertRegex(text, r"(?m)^dry_run\s*=\s*true\s*$")
        self.assertRegex(text, r'(?m)^ollama_model\s*=\s*"llama-test:1b"\s*$')

        raw = self.api.service.config.raw["vema"]
        self.assertTrue(raw["enabled"])
        self.assertTrue(raw["dry_run"])
        self.assertEqual(raw["ollama_model"], "llama-test:1b")
        # Lazy clients invalidated for next wake
        self.assertIsNone(self.api.service._maestro_client)
        self.assertIsNone(self.api.service._vema_sanitize_client)

    def test_bootstrap_includes_vema_keys(self) -> None:
        self.api.speech.snapshot.return_value = MagicMock(
            mode="macos_dictation",
            phase="idle",
            whisper_ready=False,
            worker_pid=None,
        )
        self.api.always.enabled = False
        self.api.always.phase = "disabled"
        self.api.always.locale = "en_US"
        self.api.always.on_device = False
        self.api.always.engine = "apple"
        self.api.always.snapshot.return_value = MagicMock(
            locales=["en_US", "es_ES"],
            engines=["apple"],
            binary_ok=True,
        )
        self.api.service.client.reachable.return_value = (True, "ok")
        self.api.service.client.model_available.return_value = (True, "ok")
        self.api.service.client.model = "laya:multilingual"
        self.api.service.client.acceptance_threshold = 0.8
        self.api.service.client.base_url = "http://127.0.0.1:11435"
        boot = self.api.bootstrap()
        self.assertIn("vema_enabled", boot)
        self.assertFalse(boot["vema_enabled"])
        self.assertEqual(boot["vema_transport"], "stub")


class VemaSettingsUiAssetsTests(unittest.TestCase):
    def test_settings_copy_en_and_es(self) -> None:
        html = (ROOT / "ui_assets" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="vema-enabled"', html)
        self.assertIn('id="vema-dry-run"', html)
        self.assertIn('id="vema-ollama-model"', html)
        self.assertIn('id="vema-transport-value"', html)
        self.assertIn("Maestro (VEMA)", html)
        self.assertIn("ask Maestro", html)
        self.assertIn("dile a Maestro", html)
        # Both locale strings present on hint
        self.assertIn("Desactivado por defecto", html)
        js = (ROOT / "ui_assets" / "app.js").read_text(encoding="utf-8")
        self.assertIn("VEMA_COPY", js)
        self.assertIn("set_vema_enabled", js)
        self.assertIn("Permitir enviar tareas a Maestro", js)
        ui = (ROOT / "ui.py").read_text(encoding="utf-8")
        self.assertIn("get_vema_settings", ui)
        self.assertIn("set_vema_ollama_model", ui)


if __name__ == "__main__":
    unittest.main()
