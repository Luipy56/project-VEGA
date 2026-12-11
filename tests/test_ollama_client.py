"""Unit tests for Phase 2B local Ollama client (FEAT 0005 / 1403)."""

from __future__ import annotations

import json
import sys
import unittest
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import patch
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.ollama_client import (  # noqa: E402
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    OllamaClient,
    OllamaConfig,
    health_check,
)
from main import load_config  # noqa: E402


class _FakeResp:
    def __init__(self, payload: Any, content_type: str = "application/json") -> None:
        if isinstance(payload, (dict, list)):
            raw = json.dumps(payload).encode("utf-8")
        elif isinstance(payload, bytes):
            raw = payload
        else:
            raw = str(payload).encode("utf-8")
        self._raw = raw
        self.headers = {"Content-Type": content_type}

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> _FakeResp:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class _FakeOpener:
    def __init__(self, handler: Any) -> None:
        self._handler = handler

    def open(self, req: Any, timeout: float = 0) -> Any:
        return self._handler(req, timeout)


class OllamaConfigTests(unittest.TestCase):
    def test_from_mapping_defaults(self) -> None:
        cfg = OllamaConfig.from_mapping({})
        self.assertEqual(cfg.base_url, DEFAULT_BASE_URL)
        self.assertEqual(cfg.model, DEFAULT_MODEL)
        self.assertEqual(cfg.timeout_seconds, 60.0)

    def test_from_mapping_keys(self) -> None:
        cfg = OllamaConfig.from_mapping(
            {
                "ollama_base_url": "http://localhost:11434/",
                "ollama_model": "llama3.2:3b",
                "ollama_timeout_seconds": 12,
            }
        )
        self.assertEqual(cfg.base_url, "http://localhost:11434")
        self.assertEqual(cfg.model, "llama3.2:3b")
        self.assertEqual(cfg.timeout_seconds, 12.0)

    def test_config_toml_keys(self) -> None:
        app = load_config(ROOT / "config.toml")
        raw = app.raw.get("context", {}) or {}
        cfg = OllamaConfig.from_mapping(raw)
        self.assertEqual(cfg.base_url, "http://127.0.0.1:11434")
        self.assertEqual(cfg.model, "qwen3.5:9b")
        self.assertGreater(cfg.timeout_seconds, 0)


class LoopbackGuardTests(unittest.TestCase):
    def test_rejects_cloud_host(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            OllamaClient(base_url="https://api.openai.com/v1")
        self.assertIn("loopback", str(ctx.exception).casefold())

    def test_rejects_lan_host(self) -> None:
        with self.assertRaises(ValueError):
            OllamaClient(base_url="http://192.168.1.10:11434")

    def test_health_check_cloud_no_crash(self) -> None:
        h = health_check(base_url="https://example.com")
        self.assertFalse(h.ok)
        self.assertIn("loopback", h.detail.casefold())


class HealthMockTests(unittest.TestCase):
    def test_unreachable_returns_clear_error(self) -> None:
        def boom(req: Any, timeout: float) -> Any:
            raise URLError("Connection refused")

        with patch(
            "urllib.request.build_opener",
            return_value=_FakeOpener(boom),
        ):
            h = OllamaClient().health()
        self.assertFalse(h.ok)
        self.assertIn("unreachable", h.detail.casefold())
        self.assertEqual(h.models, [])

    def test_up_but_missing_model(self) -> None:
        def handler(req: Any, timeout: float) -> Any:
            return _FakeResp({"models": [{"name": "llama3.2:1b"}]})

        with patch(
            "urllib.request.build_opener",
            return_value=_FakeOpener(handler),
        ):
            h = OllamaClient(model="qwen2.5:3b").health()
        self.assertFalse(h.ok)
        self.assertIn("not installed", h.detail.casefold())
        self.assertIn("llama3.2:1b", h.models)

    def test_healthy(self) -> None:
        def handler(req: Any, timeout: float) -> Any:
            return _FakeResp(
                {"models": [{"name": "qwen2.5:3b"}, {"name": "llama3.2:3b"}]}
            )

        with patch(
            "urllib.request.build_opener",
            return_value=_FakeOpener(handler),
        ):
            h = OllamaClient(model="qwen2.5:3b").health()
        self.assertTrue(h.ok)
        self.assertIn("qwen2.5:3b", h.models)


class ChatGenerateMockTests(unittest.TestCase):
    def test_chat_ok(self) -> None:
        seen: dict[str, Any] = {}

        def handler(req: Any, timeout: float) -> Any:
            seen["url"] = req.full_url
            seen["method"] = req.get_method()
            body = json.loads(req.data.decode("utf-8"))
            seen["body"] = body
            return _FakeResp(
                {
                    "model": "qwen2.5:3b",
                    "message": {"role": "assistant", "content": " You said X. "},
                    "done": True,
                }
            )

        with patch(
            "urllib.request.build_opener",
            return_value=_FakeOpener(handler),
        ):
            result = OllamaClient().chat(
                [{"role": "user", "content": "what was I saying?"}],
                system="Be brief.",
            )
        self.assertTrue(result.ok)
        self.assertEqual(result.text, "You said X.")
        self.assertTrue(seen["url"].endswith("/api/chat"))
        self.assertEqual(seen["method"], "POST")
        self.assertFalse(seen["body"]["stream"])
        self.assertIs(seen["body"].get("think"), False)
        self.assertEqual(seen["body"]["messages"][0]["role"], "system")
        self.assertEqual(seen["body"]["messages"][1]["content"], "what was I saying?")

    def test_generate_ok(self) -> None:
        def handler(req: Any, timeout: float) -> Any:
            self.assertTrue(req.full_url.endswith("/api/generate"))
            return _FakeResp({"response": "reminder text", "done": True})

        with patch(
            "urllib.request.build_opener",
            return_value=_FakeOpener(handler),
        ):
            result = OllamaClient().generate("summarize", system="short")
        self.assertTrue(result.ok)
        self.assertEqual(result.text, "reminder text")

    def test_http_error_no_crash(self) -> None:
        def handler(req: Any, timeout: float) -> Any:
            raise HTTPError(
                req.full_url,
                500,
                "err",
                hdrs=None,  # type: ignore[arg-type]
                fp=BytesIO(b'{"error":"model busy"}'),
            )

        with patch(
            "urllib.request.build_opener",
            return_value=_FakeOpener(handler),
        ):
            result = OllamaClient().chat([{"role": "user", "content": "hi"}])
        self.assertFalse(result.ok)
        self.assertEqual(result.text, "")
        self.assertIn("busy", result.reason.casefold())

    def test_transport_error_no_crash(self) -> None:
        def handler(req: Any, timeout: float) -> Any:
            raise TimeoutError("timed out")

        with patch(
            "urllib.request.build_opener",
            return_value=_FakeOpener(handler),
        ):
            result = OllamaClient().generate("hi")
        self.assertFalse(result.ok)
        self.assertIn("timed out", result.reason.casefold())


class NoListenCouplingTests(unittest.TestCase):
    def test_ollama_module_does_not_import_listen(self) -> None:
        import ast

        src = (ROOT / "context" / "ollama_client.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        imports: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".")[0])
        self.assertNotIn("listen", imports)
        self.assertNotIn("speech", imports)
        self.assertNotIn("ui", imports)


if __name__ == "__main__":
    unittest.main()
