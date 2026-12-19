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


def _normalize_speech_display(obj: dict[str, Any], *, allow_actions: bool) -> dict[str, Any]:
    unknown = set(obj) - ({"speech", "display", "actions"} if allow_actions else {"speech", "display"})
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
        speech = out.get("speech")
        if obj["display"] != "" and obj["display"] != speech:
            out["display"] = obj["display"]

    return out


def validate_response(data: Any) -> dict[str, Any]:
    """Validate and normalize a model JSON object. Never executes actions."""
    obj = _require_object(data)
    out = _normalize_speech_display(obj, allow_actions=True)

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
            if op in seen_ops:
                raise ValidationError(f"duplicate operation: {op}")
            seen_ops.add(op)
            normalized.append({"operation": op})
        if normalized:
            out["actions"] = normalized

    return out


def validate_response_only(data: Any) -> dict[str, Any]:
    """Post-operation round: speech/display only. Reject actions fail-closed."""
    obj = _require_object(data)
    if "actions" in obj:
        raise ValidationError("actions not permitted in response-only round")
    return _normalize_speech_display(obj, allow_actions=False)


def parse_and_validate(
    raw: str | bytes | dict[str, Any],
    *,
    response_only: bool = False,
) -> dict[str, Any]:
    if isinstance(raw, dict):
        data = raw
    else:
        text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw)
        text = text.strip()
        if not text:
            raise ValidationError("empty response")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"malformed JSON: {exc}") from exc
    if response_only:
        return validate_response_only(data)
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
