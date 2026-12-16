"""Ollama /api/chat client for future live UAT. Not used in offline Phase 2B.1."""
from __future__ import annotations

import json
import urllib.request
from typing import Any


def chat(
    messages: list[dict[str, str]],
    *,
    schema: dict[str, Any],
    model: str = "qwen3.5:9b",
    base_url: str = "http://127.0.0.1:11434",
    temperature: float = 0.0,
    timeout_s: float = 120.0,
) -> dict[str, Any]:
    """Native structured output via format=<JSON schema>. think=false."""
    body = {
        "model": model,
        "messages": messages,
        "stream": False,
        "format": schema,
        "options": {
            "temperature": temperature,
            "think": False,
        },
    }
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    message = payload.get("message") or {}
    return {
        "raw_content": message.get("content") or "",
        "usage": {
            "prompt_eval_count": payload.get("prompt_eval_count"),
            "eval_count": payload.get("eval_count"),
        },
        "data_class": "measured_provider",
    }
