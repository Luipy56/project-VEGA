"""Unit tests for VEMA JSON Schema stub (FEAT 2101 / protocol doc)."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCHEMA_PATH = ROOT / "context" / "vema_schema.json"

SAMPLE_TASK_CREATE = {
    "vema": "0.1",
    "id": "11111111-2222-3333-4444-555555555555",
    "ts": "2026-12-11T17:00:00Z",
    "source": "vega",
    "kind": "task.create",
    "auth": {"device": "homemacs", "user": "local"},
    "payload": {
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
    },
}


def _load_schema() -> dict:
    with SCHEMA_PATH.open(encoding="utf-8") as fh:
        return json.load(fh)


def _validator():
    try:
        import jsonschema
        from jsonschema import Draft202012Validator
    except ImportError as exc:  # pragma: no cover - env misconfig
        raise unittest.SkipTest(
            "jsonschema is required for VEMA schema tests; "
            "install with: .venv/bin/pip install 'jsonschema>=4.20'"
        ) from exc
    schema = _load_schema()
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


class VemaSchemaFileTests(unittest.TestCase):
    def test_schema_file_exists(self) -> None:
        self.assertTrue(SCHEMA_PATH.is_file(), f"missing {SCHEMA_PATH}")

    def test_schema_declares_task_create_payload(self) -> None:
        schema = _load_schema()
        defs = schema.get("$defs") or {}
        self.assertIn("envelope", defs)
        self.assertIn("task_create_payload", defs)
        required = set(defs["task_create_payload"].get("required") or [])
        self.assertEqual(required, {"title", "prompt"})


class VemaSchemaValidationTests(unittest.TestCase):
    def test_sample_task_create_validates(self) -> None:
        validator = _validator()
        errors = sorted(validator.iter_errors(SAMPLE_TASK_CREATE), key=lambda e: e.path)
        self.assertEqual(errors, [], msg="; ".join(e.message for e in errors))

    def test_task_create_payload_alone_validates(self) -> None:
        try:
            from jsonschema import Draft202012Validator
        except ImportError as exc:  # pragma: no cover
            raise unittest.SkipTest("jsonschema required") from exc
        schema = _load_schema()
        payload_schema = {
            "$schema": schema["$schema"],
            "$defs": schema["$defs"],
            "$ref": "#/$defs/task_create_payload",
        }
        Draft202012Validator(payload_schema).validate(SAMPLE_TASK_CREATE["payload"])

    def test_missing_title_rejected(self) -> None:
        validator = _validator()
        bad = json.loads(json.dumps(SAMPLE_TASK_CREATE))
        del bad["payload"]["title"]
        with self.assertRaises(Exception):
            validator.validate(bad)

    def test_wrong_kind_const_rejected(self) -> None:
        validator = _validator()
        bad = json.loads(json.dumps(SAMPLE_TASK_CREATE))
        bad["vema"] = "9.9"
        with self.assertRaises(Exception):
            validator.validate(bad)


if __name__ == "__main__":
    unittest.main()
