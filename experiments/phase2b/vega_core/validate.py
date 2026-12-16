"""Strict validation for VEGA Core structured responses (stdlib only)."""
from __future__ import annotations

import json
from typing import Any


SUPPORTED_OPERATIONS = frozenset({"system_status"})
MAX_SPEECH = 4000
MAX_DISPLAY = 8000
MAX_ACTIONS = 8


class ValidationError(ValueError):
    """Fail-closed validation failure."""


def _require_object(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValidationError("response must be a JSON object")
    return data


def validate_response(data: Any) -> dict[str, Any]:
    """Validate and normalize a model JSON object. Never executes actions."""
    obj = _require_object(data)
    unknown = set(obj) - {"speech", "display", "actions"}
    if unknown:
        raise ValidationError(f"unknown fields: {sorted(unknown)}")

    out: dict[str, Any] = {}

    if "speech" in obj:
        if not isinstance(obj["speech"], str):
            raise ValidationError("speech must be a string")
        if len(obj["speech"]) > MAX_SPEECH:
            raise ValidationError("speech exceeds maxLength")
        if obj["speech"] != "":
            out["speech"] = obj["speech"]

    if "display" in obj:
        if not isinstance(obj["display"], str):
            raise ValidationError("display must be a string")
        if len(obj["display"]) > MAX_DISPLAY:
            raise ValidationError("display exceeds maxLength")
        # Drop display when it merely duplicates speech
        speech = out.get("speech")
        if obj["display"] != "" and obj["display"] != speech:
            out["display"] = obj["display"]

    if "actions" in obj:
        actions = obj["actions"]
        if not isinstance(actions, list):
            raise ValidationError("actions must be an array")
        if len(actions) > MAX_ACTIONS:
            raise ValidationError("actions exceeds maxItems")
        normalized: list[dict[str, str]] = []
        seen_ops: set[str] = set()
        for i, item in enumerate(actions):
            if not isinstance(item, dict):
                raise ValidationError(f"actions[{i}] must be an object")
            unknown_a = set(item) - {"operation"}
            if unknown_a:
                raise ValidationError(f"actions[{i}] unknown fields: {sorted(unknown_a)}")
            if "operation" not in item:
                raise ValidationError(f"actions[{i}] missing operation")
            op = item["operation"]
            if not isinstance(op, str):
                raise ValidationError(f"actions[{i}].operation must be a string")
            if op not in SUPPORTED_OPERATIONS:
                raise ValidationError(f"unsupported operation: {op}")
            # Duplicate operation handling: keep first, reject extras fail-closed
            if op in seen_ops:
                raise ValidationError(f"duplicate operation: {op}")
            seen_ops.add(op)
            normalized.append({"operation": op})
        if normalized:
            out["actions"] = normalized

    return out


def parse_and_validate(raw: str | bytes | dict[str, Any]) -> dict[str, Any]:
    if isinstance(raw, dict):
        return validate_response(raw)
    text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw)
    text = text.strip()
    if not text:
        raise ValidationError("empty response")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"malformed JSON: {exc}") from exc
    return validate_response(data)


def route_outputs(validated: dict[str, Any]) -> dict[str, Any]:
    """speech / display / actions routing per GO."""
    speech = validated.get("speech")
    display = validated.get("display", speech)
    actions = list(validated.get("actions") or [])
    return {
        "speech": speech,
        "display": display,
        "actions": actions,
        "silent": speech is None and display is None and not actions,
    }
