"""Structured Qwen response contract for VEGA LLM orchestration (FEAT 2503).

Statuses: complete | need_more_context | insufficient_context.
Local JSON Schema validation; Ollama ``format`` gets the same schema object.
No tools, filesystem, or shell side effects.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

logger = logging.getLogger(__name__)

SCHEMA_PATH = Path(__file__).resolve().with_name("llm_response_schema.json")

STATUS_COMPLETE = "complete"
STATUS_NEED_MORE_CONTEXT = "need_more_context"
STATUS_INSUFFICIENT_CONTEXT = "insufficient_context"

LlmStatus = Literal["complete", "need_more_context", "insufficient_context"]
VALID_STATUSES = frozenset(
    {STATUS_COMPLETE, STATUS_NEED_MORE_CONTEXT, STATUS_INSUFFICIENT_CONTEXT}
)

ANSWER_MAX = 8000

_FENCE_RE = re.compile(
    r"^\s*```(?:json)?\s*(.*?)\s*```\s*$",
    re.IGNORECASE | re.DOTALL,
)

_schema_cache: dict[str, Any] | None = None
_validator_cache: Any = None


@dataclass(frozen=True)
class LlmResponse:
    """Typed Qwen orchestration reply after local schema validation."""

    status: LlmStatus
    answer: str | None

    @property
    def user_facing_answer(self) -> str | None:
        """Text safe to show in the Response Panel (None when expanding context)."""
        if self.status == STATUS_NEED_MORE_CONTEXT:
            return None
        return self.answer


@dataclass(frozen=True)
class LlmResponseParseResult:
    """Parse/validate outcome. ``ok=False`` must never become a panel success."""

    ok: bool
    response: LlmResponse | None
    reason: str
    raw_text: str = ""
    raw_obj: dict[str, Any] | None = None


def load_llm_response_schema() -> dict[str, Any]:
    """Load Draft 2020-12 schema from disk (cached)."""
    global _schema_cache
    if _schema_cache is None:
        with SCHEMA_PATH.open(encoding="utf-8") as fh:
            _schema_cache = json.load(fh)
    return _schema_cache


def ollama_format_schema() -> dict[str, Any]:
    """Schema object for Ollama ``format`` (structured outputs).

    Ollama accepts a JSON Schema object; conditional ``allOf``/``if`` rules are
    enforced again locally after parse so garbage never counts as success.
    """
    return load_llm_response_schema()


def _validator() -> Any:
    global _validator_cache
    if _validator_cache is not None:
        return _validator_cache
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:  # pragma: no cover - env misconfig
        raise RuntimeError(
            "jsonschema is required for LLM response validation; "
            "install with: pip install 'jsonschema>=4.20'"
        ) from exc
    schema = load_llm_response_schema()
    Draft202012Validator.check_schema(schema)
    _validator_cache = Draft202012Validator(schema)
    return _validator_cache


def validate_llm_response_obj(obj: Any) -> LlmResponseParseResult:
    """Validate a decoded object against the schema + empty-answer rules."""
    if not isinstance(obj, dict):
        return LlmResponseParseResult(
            ok=False,
            response=None,
            reason="response is not a JSON object",
            raw_obj=None,
        )
    try:
        validator = _validator()
    except RuntimeError as exc:
        return LlmResponseParseResult(
            ok=False,
            response=None,
            reason=str(exc),
            raw_obj=obj,
        )
    errors = sorted(validator.iter_errors(obj), key=lambda e: list(e.path))
    if errors:
        msg = "; ".join(e.message for e in errors[:3])
        return LlmResponseParseResult(
            ok=False,
            response=None,
            reason=f"schema validation failed: {msg}",
            raw_obj=obj,
        )

    status = str(obj.get("status") or "").strip()
    if status not in VALID_STATUSES:
        return LlmResponseParseResult(
            ok=False,
            response=None,
            reason=f"invalid status {status!r}",
            raw_obj=obj,
        )

    answer_raw = obj.get("answer")
    if status == STATUS_NEED_MORE_CONTEXT:
        if answer_raw is not None:
            return LlmResponseParseResult(
                ok=False,
                response=None,
                reason="need_more_context requires answer=null",
                raw_obj=obj,
            )
        return LlmResponseParseResult(
            ok=True,
            response=LlmResponse(status=STATUS_NEED_MORE_CONTEXT, answer=None),
            reason="ok",
            raw_obj=obj,
        )

    if not isinstance(answer_raw, str):
        return LlmResponseParseResult(
            ok=False,
            response=None,
            reason=f"{status} requires a non-empty string answer",
            raw_obj=obj,
        )
    answer = answer_raw.strip()
    if not answer:
        return LlmResponseParseResult(
            ok=False,
            response=None,
            reason=f"{status} requires a non-empty string answer",
            raw_obj=obj,
        )
    if len(answer) > ANSWER_MAX:
        answer = answer[:ANSWER_MAX].rstrip()

    return LlmResponseParseResult(
        ok=True,
        response=LlmResponse(status=status, answer=answer),  # type: ignore[arg-type]
        reason="ok",
        raw_obj=obj,
    )


def _strip_code_fence(text: str) -> str:
    raw = (text or "").strip()
    match = _FENCE_RE.match(raw)
    if match:
        return match.group(1).strip()
    return raw


def _extract_json_object(text: str) -> dict[str, Any] | None:
    cleaned = _strip_code_fence(text)
    if not cleaned:
        return None
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def parse_llm_response(text: str) -> LlmResponseParseResult:
    """Parse model text into a validated ``LlmResponse``. Never raises."""
    raw_text = text or ""
    if not raw_text.strip():
        return LlmResponseParseResult(
            ok=False,
            response=None,
            reason="empty model response",
            raw_text=raw_text,
        )
    obj = _extract_json_object(raw_text)
    if obj is None:
        return LlmResponseParseResult(
            ok=False,
            response=None,
            reason="model response was not valid JSON object",
            raw_text=raw_text,
        )
    result = validate_llm_response_obj(obj)
    return LlmResponseParseResult(
        ok=result.ok,
        response=result.response,
        reason=result.reason,
        raw_text=raw_text,
        raw_obj=result.raw_obj,
    )
