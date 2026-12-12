"""Unit tests for structured Qwen response contract (FEAT 2503)."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.llm_response import (  # noqa: E402
    SCHEMA_PATH,
    STATUS_COMPLETE,
    STATUS_INSUFFICIENT_CONTEXT,
    STATUS_DELEGATE_TO_MAESTRO,
    STATUS_NEED_MORE_CONTEXT,
    load_llm_response_schema,
    ollama_format_schema,
    parse_llm_response,
    validate_llm_response_obj,
)
from context.ollama_client import OllamaClient, StructuredChatResult  # noqa: E402


def _validator():
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:  # pragma: no cover
        raise unittest.SkipTest(
            "jsonschema required; install with: "
            ".venv/bin/pip install 'jsonschema>=4.20'"
        ) from exc
    schema = load_llm_response_schema()
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


class LlmResponseSchemaFileTests(unittest.TestCase):
    def test_schema_file_exists(self) -> None:
        self.assertTrue(SCHEMA_PATH.is_file(), f"missing {SCHEMA_PATH}")

    def test_schema_statuses(self) -> None:
        schema = load_llm_response_schema()
        status = (schema.get("properties") or {}).get("status") or {}
        self.assertEqual(
            set(status.get("enum") or []),
            {
                STATUS_COMPLETE,
                STATUS_NEED_MORE_CONTEXT,
                STATUS_INSUFFICIENT_CONTEXT,
                STATUS_DELEGATE_TO_MAESTRO,
            },
        )

    def test_ollama_format_schema_is_object(self) -> None:
        fmt = ollama_format_schema()
        self.assertEqual(fmt.get("type"), "object")
        self.assertIn("status", (fmt.get("properties") or {}))


class LlmResponseValidationTests(unittest.TestCase):
    def test_complete_with_answer(self) -> None:
        result = validate_llm_response_obj(
            {"status": "complete", "answer": "You mentioned milk."}
        )
        self.assertTrue(result.ok)
        assert result.response is not None
        self.assertEqual(result.response.status, STATUS_COMPLETE)
        self.assertEqual(result.response.answer, "You mentioned milk.")
        self.assertEqual(
            result.response.user_facing_answer, "You mentioned milk."
        )

    def test_need_more_context_null_answer(self) -> None:
        result = validate_llm_response_obj(
            {"status": "need_more_context", "answer": None}
        )
        self.assertTrue(result.ok)
        assert result.response is not None
        self.assertEqual(result.response.status, STATUS_NEED_MORE_CONTEXT)
        self.assertIsNone(result.response.answer)
        self.assertIsNone(result.response.user_facing_answer)

    def test_insufficient_context_with_answer(self) -> None:
        result = validate_llm_response_obj(
            {
                "status": "insufficient_context",
                "answer": "I do not have enough recent context.",
            }
        )
        self.assertTrue(result.ok)
        assert result.response is not None
        self.assertEqual(result.response.status, STATUS_INSUFFICIENT_CONTEXT)
        self.assertIn("enough", result.response.answer or "")

    def test_jsonschema_accepts_three_statuses(self) -> None:
        validator = _validator()
        samples = [
            {"status": "complete", "answer": "ok"},
            {"status": "need_more_context", "answer": None},
            {"status": "insufficient_context", "answer": "not enough"},
        ]
        for sample in samples:
            errors = list(validator.iter_errors(sample))
            self.assertEqual(errors, [], msg=f"{sample}: {errors}")

    def test_complete_empty_answer_rejected(self) -> None:
        result = validate_llm_response_obj({"status": "complete", "answer": ""})
        self.assertFalse(result.ok)
        self.assertIsNone(result.response)
        self.assertIn("non-empty", result.reason.casefold())

    def test_complete_whitespace_answer_rejected(self) -> None:
        result = validate_llm_response_obj(
            {"status": "complete", "answer": "   "}
        )
        self.assertFalse(result.ok)

    def test_need_more_context_string_answer_rejected(self) -> None:
        result = validate_llm_response_obj(
            {"status": "need_more_context", "answer": "wait"}
        )
        self.assertFalse(result.ok)
        self.assertIsNone(result.response)

    def test_insufficient_empty_answer_rejected(self) -> None:
        result = validate_llm_response_obj(
            {"status": "insufficient_context", "answer": ""}
        )
        self.assertFalse(result.ok)

    def test_garbage_json_rejected(self) -> None:
        result = parse_llm_response("not json at all")
        self.assertFalse(result.ok)
        self.assertIsNone(result.response)
        self.assertIn("json", result.reason.casefold())

    def test_markdown_fence_complete_parses(self) -> None:
        text = '```json\n{"status":"complete","answer":"Hello"}\n```'
        result = parse_llm_response(text)
        self.assertTrue(result.ok)
        assert result.response is not None
        self.assertEqual(result.response.answer, "Hello")

    def test_extra_keys_rejected(self) -> None:
        result = validate_llm_response_obj(
            {"status": "complete", "answer": "x", "tool": "open_chrome"}
        )
        self.assertFalse(result.ok)

    def test_unknown_status_rejected(self) -> None:
        result = validate_llm_response_obj(
            {"status": "thinking", "answer": "x"}
        )
        self.assertFalse(result.ok)

    def test_empty_model_text_rejected(self) -> None:
        result = parse_llm_response("")
        self.assertFalse(result.ok)
        self.assertIn("empty", result.reason.casefold())


class _FakeResp:
    def __init__(self, payload: Any, content_type: str = "application/json") -> None:
        if isinstance(payload, (dict, list)):
            raw = json.dumps(payload).encode("utf-8")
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


class StructuredChatMockTests(unittest.TestCase):
    def test_chat_structured_ok_complete(self) -> None:
        seen: dict[str, Any] = {}

        def handler(req: Any, timeout: float) -> Any:
            body = json.loads(req.data.decode("utf-8"))
            seen["body"] = body
            return _FakeResp(
                {
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(
                            {"status": "complete", "answer": "Reminder: eggs."}
                        ),
                    },
                    "done": True,
                }
            )

        with patch(
            "urllib.request.build_opener",
            return_value=_FakeOpener(handler),
        ):
            result = OllamaClient().chat_structured(
                [{"role": "user", "content": "what was I saying?"}],
                system="Reply with structured JSON only.",
            )
        self.assertIsInstance(result, StructuredChatResult)
        self.assertTrue(result.ok)
        assert result.response is not None
        self.assertEqual(result.response.status, STATUS_COMPLETE)
        self.assertEqual(result.response.answer, "Reminder: eggs.")
        self.assertIs(seen["body"].get("think"), False)
        fmt = seen["body"].get("format")
        self.assertIsInstance(fmt, dict)
        self.assertEqual(fmt.get("type"), "object")

    def test_chat_structured_rejects_garbage(self) -> None:
        def handler(req: Any, timeout: float) -> Any:
            return _FakeResp(
                {
                    "message": {"role": "assistant", "content": "sure thing!"},
                    "done": True,
                }
            )

        with patch(
            "urllib.request.build_opener",
            return_value=_FakeOpener(handler),
        ):
            result = OllamaClient().chat_structured(
                [{"role": "user", "content": "hi"}]
            )
        self.assertFalse(result.ok)
        self.assertIsNone(result.response)
        self.assertIn("json", result.reason.casefold())

    def test_chat_structured_transport_failure_not_success(self) -> None:
        def handler(req: Any, timeout: float) -> Any:
            raise TimeoutError("timed out")

        with patch(
            "urllib.request.build_opener",
            return_value=_FakeOpener(handler),
        ):
            result = OllamaClient().chat_structured(
                [{"role": "user", "content": "hi"}]
            )
        self.assertFalse(result.ok)
        self.assertIsNone(result.response)
        self.assertIn("timed out", result.reason.casefold())

    def test_chat_accepts_format_dict(self) -> None:
        seen: dict[str, Any] = {}

        def handler(req: Any, timeout: float) -> Any:
            seen["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeResp(
                {"message": {"role": "assistant", "content": "{}"}, "done": True}
            )

        schema = {"type": "object", "properties": {"x": {"type": "string"}}}
        with patch(
            "urllib.request.build_opener",
            return_value=_FakeOpener(handler),
        ):
            OllamaClient().chat(
                [{"role": "user", "content": "hi"}],
                format=schema,
            )
        self.assertEqual(seen["body"]["format"], schema)


class NoSideEffectsTests(unittest.TestCase):
    def test_llm_response_module_imports_are_safe(self) -> None:
        import ast

        src = (ROOT / "context" / "llm_response.py").read_text(encoding="utf-8")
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
        self.assertNotIn("tools", imports)
        self.assertNotIn("ui", imports)




    def test_delegate_to_maestro_ok(self) -> None:
        result = validate_llm_response_obj(
            {
                "status": "delegate_to_maestro",
                "answer": None,
                "maestro_request": {
                    "kind": "query",
                    "prompt": "List active Maestro sessions",
                },
            }
        )
        self.assertTrue(result.ok, result.reason)
        assert result.response is not None
        self.assertEqual(result.response.status, "delegate_to_maestro")
        self.assertIsNone(result.response.answer)
        self.assertIsNotNone(result.response.maestro_request)
        self.assertEqual(result.response.maestro_request.kind, "query")

    def test_delegate_requires_request(self) -> None:
        result = validate_llm_response_obj(
            {"status": "delegate_to_maestro", "answer": None}
        )
        self.assertFalse(result.ok)

if __name__ == "__main__":
    unittest.main()
