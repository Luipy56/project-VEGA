"""Unit tests for MaestroClient protocol + StubMaestroClient (FEAT 2102)."""

from __future__ import annotations

import logging
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.maestro_client import (  # noqa: E402
    DEFAULT_TRANSPORT,
    MaestroClient,
    MaestroClientError,
    StubMaestroClient,
    VemaConfig,
    maestro_client_from_mapping,
)
from main import load_config  # noqa: E402

SAMPLE_PAYLOAD = {
    "title": "Review Redmine #8564",
    "prompt": "Ask Maestro to review Redmine issue 8564 and summarize blockers.",
    "context_excerpt": "earlier: need status on phase 2C",
    "locale": "es_ES",
    "priority": "normal",
    "dry_run": True,
    "hints": {
        "catalog_project": None,
        "hosts": [],
        "tags": ["vega", "voice"],
    },
}

SAMPLE_ENVELOPE = {
    "vema": "0.1",
    "id": "11111111-2222-3333-4444-555555555555",
    "ts": "2026-12-11T17:00:00Z",
    "source": "vega",
    "kind": "task.create",
    "auth": {"device": "homemacs", "user": "local"},
    "payload": SAMPLE_PAYLOAD,
}


class VemaConfigTests(unittest.TestCase):
    def test_defaults(self) -> None:
        cfg = VemaConfig.from_mapping({})
        self.assertFalse(cfg.enabled)
        self.assertFalse(cfg.smart_session_client)
        self.assertEqual(cfg.transport, DEFAULT_TRANSPORT)
        self.assertFalse(cfg.dry_run)

    def test_config_toml_keys(self) -> None:
        app = load_config(ROOT / "config.toml")
        raw = app.raw.get("vema", {}) or {}
        cfg = VemaConfig.from_mapping(raw)
        # Shipped default: disabled until operator enables VEMA; HTTP transport ready.
        self.assertFalse(cfg.enabled)
        self.assertTrue(cfg.smart_session_client)
        self.assertEqual(cfg.transport, "http")


class StubMaestroClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = StubMaestroClient()

    def test_implements_protocol(self) -> None:
        self.assertIsInstance(self.client, MaestroClient)
        self.assertTrue(callable(getattr(self.client, "request_status", None)))

    def test_create_task_returns_id_and_get_status(self) -> None:
        task_id = self.client.create_task(SAMPLE_PAYLOAD)
        self.assertTrue(task_id.startswith("stub-"))
        status = self.client.get_status(task_id)
        self.assertTrue(status["ok"])
        self.assertEqual(status["id"], task_id)
        self.assertEqual(status["status"], "queued")
        self.assertEqual(status["title"], SAMPLE_PAYLOAD["title"])
        self.assertEqual(status["transport"], "stub")

    def test_create_task_accepts_envelope(self) -> None:
        task_id = self.client.create_task(SAMPLE_ENVELOPE)
        status = self.client.get_status(task_id)
        self.assertTrue(status["ok"])
        self.assertEqual(status["title"], SAMPLE_PAYLOAD["title"])

    def test_invalid_payload_rejected(self) -> None:
        bad = dict(SAMPLE_PAYLOAD)
        del bad["title"]
        with self.assertRaises(MaestroClientError):
            self.client.create_task(bad)

    def test_invalid_envelope_rejected(self) -> None:
        bad = dict(SAMPLE_ENVELOPE)
        bad["vema"] = "9.9"
        with self.assertRaises(MaestroClientError):
            self.client.create_task(bad)

    def test_unknown_task_status(self) -> None:
        status = self.client.get_status("stub-missing")
        self.assertFalse(status["ok"])
        self.assertEqual(status["status"], "unknown")

    def test_ping(self) -> None:
        self.assertTrue(self.client.ping())

    def test_no_network_on_create(self) -> None:
        with patch("urllib.request.urlopen") as urlopen:
            task_id = self.client.create_task(SAMPLE_PAYLOAD)
            self.assertTrue(task_id)
            urlopen.assert_not_called()

    def test_logs_without_prompt_secrets(self) -> None:
        with self.assertLogs("context.maestro_client", level=logging.INFO) as cm:
            self.client.create_task(
                {
                    **SAMPLE_PAYLOAD,
                    "prompt": "SECRET_TOKEN=abc123-do-not-log",
                }
            )
        joined = "\n".join(cm.output)
        self.assertNotIn("SECRET_TOKEN", joined)
        self.assertNotIn("abc123-do-not-log", joined)
        self.assertIn("stub-", joined)


class FactoryTests(unittest.TestCase):
    def test_factory_stub(self) -> None:
        client = maestro_client_from_mapping({"enabled": False, "transport": "stub"})
        self.assertIsInstance(client, StubMaestroClient)
        self.assertTrue(client.ping())

    def test_factory_rejects_unknown_transport(self) -> None:
        with self.assertRaises(MaestroClientError):
            maestro_client_from_mapping({"transport": "warp"})

    def test_factory_http_forced_stub_in_tests(self) -> None:
        """Automated tests must not receive a live HttpMaestroClient by default."""
        client = maestro_client_from_mapping(
            {
                "enabled": True,
                "transport": "http",
                "base_url": "http://127.0.0.1:18765",
                "token": "test-token-not-real",
            }
        )
        self.assertIsInstance(client, StubMaestroClient)


if __name__ == "__main__":
    unittest.main()
