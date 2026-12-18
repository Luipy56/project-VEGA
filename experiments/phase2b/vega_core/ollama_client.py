"""Ollama /api/chat client for future live UAT. Offline tests use mocked HTTP."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


def build_chat_body(
    messages: list[dict[str, str]],
    *,
    schema: dict[str, Any],
    model: str = "qwen3.5:9b",
    temperature: float = 0.0,
    num_ctx: int = 32768,
    num_predict: int = 2048,
) -> dict[str, Any]:
    """Correct native /api/chat payload.

    - think=false at top level
    - options.temperature / num_ctx / num_predict
    """
    return {
        "model": model,
        "messages": messages,
        "stream": False,
        "format": schema,
        "think": False,
        "options": {
            "temperature": temperature,
            "num_ctx": int(num_ctx),
            "num_predict": int(num_predict),
        },
    }


def parse_chat_response(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize Ollama response to VegaCore provider contract."""
    message = payload.get("message") or {}
    content = message.get("content") or ""
    usage = {
        "prompt_eval_count": payload.get("prompt_eval_count"),
        "eval_count": payload.get("eval_count"),
    }
    # Keep provider-reported timings only when the payload includes them.
    for key in (
        "prompt_eval_duration",
        "eval_duration",
        "load_duration",
        "total_duration",
    ):
        if key in payload and payload.get(key) is not None:
            usage[key] = payload.get(key)
    return {
        "content": content,
        "raw_content": content,
        "usage": usage,
        "data_class": "measured_provider",
    }


def chat(
    messages: list[dict[str, str]],
    *,
    schema: dict[str, Any],
    model: str = "qwen3.5:9b",
    base_url: str = "http://127.0.0.1:11434",
    temperature: float = 0.0,
    num_ctx: int = 32768,
    num_predict: int = 2048,
    timeout_s: float = 120.0,
    opener: Any = None,
) -> dict[str, Any]:
    """POST /api/chat. `opener` may replace urllib for mocked tests."""
    body = build_chat_body(
        messages,
        schema=schema,
        model=model,
        temperature=temperature,
        num_ctx=num_ctx,
        num_predict=num_predict,
    )
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    urlopen = opener if opener is not None else urllib.request.urlopen
    try:
        with urlopen(req, timeout=timeout_s) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(f"ollama_unreachable: {exc}") from exc
    return parse_chat_response(payload)


def provider_from_chat_result(result: dict[str, Any]) -> str:
    """Extract raw JSON text for parse_and_validate."""
    return str(result.get("content") or result.get("raw_content") or "")
