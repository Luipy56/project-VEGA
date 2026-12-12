"""Local Ollama HTTP client for Phase 2B context replies.

Loopback-only. Does not talk to cloud endpoints. Callers (later FEATs) invoke
chat/generate on the wake/context path — never from the Always Listening hot path.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

if TYPE_CHECKING:
    from context.llm_response import LlmResponse, LlmResponseParseResult

DEFAULT_BASE_URL = "http://127.0.0.1:11434"
# Fallback when config omits ollama_model. Prefer config.toml; see docs/qwen35_9b_benchmark.md.
DEFAULT_MODEL = "qwen3.5:9b"
DEFAULT_TIMEOUT_SECONDS = 60.0
# Qwen 3.5 defaults think=true in Ollama; that multiplies latency. VEGA generative path wants answers.
DEFAULT_THINK = False

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


@dataclass(frozen=True)
class OllamaConfig:
    """Ollama settings (keys live under config.toml [context])."""

    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS

    @classmethod
    def from_mapping(cls, raw: dict | None) -> OllamaConfig:
        data = raw or {}
        return cls(
            base_url=str(data.get("ollama_base_url") or DEFAULT_BASE_URL).rstrip("/"),
            model=str(data.get("ollama_model") or DEFAULT_MODEL).strip() or DEFAULT_MODEL,
            timeout_seconds=float(
                data.get("ollama_timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
            ),
        )


@dataclass(frozen=True)
class OllamaHealth:
    ok: bool
    detail: str
    models: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class OllamaChatResult:
    ok: bool
    text: str
    reason: str
    raw: dict[str, Any] | None
    elapsed_ms: float


@dataclass(frozen=True)
class StructuredChatResult:
    """Validated LLM orchestration reply (schema parse + Ollama transport)."""

    ok: bool
    response: LlmResponse | None
    reason: str
    text: str
    raw: dict[str, Any] | None
    elapsed_ms: float
    parse: LlmResponseParseResult | None = None


def _assert_loopback(base_url: str) -> str:
    """Reject non-local base URLs so context replies stay on-device."""
    cleaned = (base_url or "").strip().rstrip("/")
    if not cleaned:
        raise ValueError("ollama base_url is empty")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"ollama base_url must be http(s), got {parsed.scheme!r}")
    host = (parsed.hostname or "").casefold()
    if host not in _LOOPBACK_HOSTS:
        raise ValueError(
            f"ollama base_url must be loopback (127.0.0.1/localhost), got host {host!r}"
        )
    return cleaned


class OllamaClient:
    """Thin urllib client for GET /api/tags and POST /api/chat|/api/generate."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.base_url = _assert_loopback(base_url)
        self.model = (model or DEFAULT_MODEL).strip() or DEFAULT_MODEL
        self.timeout_seconds = float(timeout_seconds)

    @classmethod
    def from_config(cls, config: OllamaConfig) -> OllamaClient:
        return cls(
            base_url=config.base_url,
            model=config.model,
            timeout_seconds=config.timeout_seconds,
        )

    def _request(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any] | str:
        url = f"{self.base_url}{path}"
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        # Bypass environment proxies for loopback.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=self.timeout_seconds) as resp:
            raw = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            if "application/json" in ctype or raw[:1] in "{[":
                return json.loads(raw)
            return raw

    def list_models(self) -> tuple[bool, list[str], str]:
        """Return (ok, model_names, detail). Never raises."""
        try:
            payload = self._request("GET", "/api/tags")
        except Exception as exc:  # noqa: BLE001 — health path must not crash
            return False, [], str(exc)
        if not isinstance(payload, dict):
            return False, [], "unexpected /api/tags response"
        names = sorted(
            {
                str(m.get("name") or m.get("model") or "").strip()
                for m in (payload.get("models") or [])
                if isinstance(m, dict) and (m.get("name") or m.get("model"))
            }
        )
        names = [n for n in names if n]
        return True, names, "ok"

    def health(self) -> OllamaHealth:
        """Reachability + configured model presence. Never raises."""
        ok, names, detail = self.list_models()
        if not ok:
            return OllamaHealth(
                ok=False,
                detail=f"Ollama unreachable at {self.base_url}: {detail}",
                models=[],
            )
        if self.model not in names:
            shown = ", ".join(names[:8]) if names else "(none)"
            return OllamaHealth(
                ok=False,
                detail=(
                    f"Ollama up but model {self.model!r} not installed "
                    f"(local tags: {shown}). Run: ollama pull {self.model}"
                ),
                models=names,
            )
        return OllamaHealth(
            ok=True,
            detail=f"Ollama ok; model {self.model} available",
            models=names,
        )

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        system: str | None = None,
        think: bool | None = DEFAULT_THINK,
        keep_alive: Any = None,
        options: dict[str, Any] | None = None,
        format: str | dict[str, Any] | None = None,
    ) -> OllamaChatResult:
        """POST /api/chat with stream=false. Never raises.

        ``think`` defaults to False so Qwen 3.5 does not emit a long reasoning
        trace on the context/VEMA path (Ollama model default is often True).
        Pass ``think=True`` only when auditing reasoning. ``keep_alive`` /
        ``options`` / ``format`` map to the Ollama chat API. ``format`` may be
        ``\"json\"`` or a JSON Schema object (structured outputs).
        """
        msgs: list[dict[str, str]] = []
        if system and system.strip():
            msgs.append({"role": "system", "content": system.strip()})
        for m in messages:
            role = str(m.get("role") or "user").strip() or "user"
            content = str(m.get("content") or "")
            msgs.append({"role": role, "content": content})
        body: dict[str, Any] = {
            "model": self.model,
            "messages": msgs,
            "stream": False,
        }
        if think is not None:
            body["think"] = think
        if keep_alive is not None:
            body["keep_alive"] = keep_alive
        if options:
            body["options"] = options
        if format is not None:
            body["format"] = format
        return self._completion("/api/chat", body, extract=_extract_chat_text)

    def chat_structured(
        self,
        messages: list[dict[str, str]],
        *,
        system: str | None = None,
        think: bool | None = DEFAULT_THINK,
        keep_alive: Any = None,
        options: dict[str, Any] | None = None,
        format: str | dict[str, Any] | None = None,
    ) -> "StructuredChatResult":
        """Chat with Ollama structured ``format`` + local LLM response validation.

        Defaults ``format`` to the VEGA LLM response schema. Malformed JSON,
        schema failures, timeouts, and transport errors yield ``ok=False`` —
        never a successful user-facing answer. No tool/filesystem side effects.
        """
        from context.llm_response import (
            LlmResponseParseResult,
            ollama_format_schema,
            parse_llm_response,
        )

        schema = ollama_format_schema() if format is None else format
        chat = self.chat(
            messages,
            system=system,
            think=think,
            keep_alive=keep_alive,
            options=options,
            format=schema,
        )
        if not chat.ok:
            return StructuredChatResult(
                ok=False,
                response=None,
                reason=chat.reason or "ollama chat failed",
                text=chat.text,
                raw=chat.raw,
                elapsed_ms=chat.elapsed_ms,
                parse=LlmResponseParseResult(
                    ok=False,
                    response=None,
                    reason=chat.reason or "ollama chat failed",
                    raw_text=chat.text,
                ),
            )
        parsed = parse_llm_response(chat.text)
        if not parsed.ok or parsed.response is None:
            return StructuredChatResult(
                ok=False,
                response=None,
                reason=parsed.reason,
                text=chat.text,
                raw=chat.raw,
                elapsed_ms=chat.elapsed_ms,
                parse=parsed,
            )
        return StructuredChatResult(
            ok=True,
            response=parsed.response,
            reason="ok",
            text=chat.text,
            raw=chat.raw,
            elapsed_ms=chat.elapsed_ms,
            parse=parsed,
        )

    def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        think: bool | None = DEFAULT_THINK,
        keep_alive: Any = None,
        options: dict[str, Any] | None = None,
        format: str | dict[str, Any] | None = None,
    ) -> OllamaChatResult:
        """POST /api/generate with stream=false. Never raises.

        Prefer ``chat`` for think control on Qwen 3.5; generate may ignore
        think on some Ollama builds. Same keep_alive/options/format as chat.
        """
        body: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt or "",
            "stream": False,
        }
        if system and system.strip():
            body["system"] = system.strip()
        if think is not None:
            body["think"] = think
        if keep_alive is not None:
            body["keep_alive"] = keep_alive
        if options:
            body["options"] = options
        if format is not None:
            body["format"] = format
        return self._completion("/api/generate", body, extract=_extract_generate_text)

    def _completion(
        self,
        path: str,
        body: dict[str, Any],
        *,
        extract: Any,
    ) -> OllamaChatResult:
        t0 = time.perf_counter()
        try:
            payload = self._request("POST", path, body)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            try:
                err = json.loads(detail)
                msg = str(err.get("error") or detail)[:300]
            except json.JSONDecodeError:
                msg = f"HTTP {exc.code}: {detail[:200]}"
            return OllamaChatResult(
                ok=False,
                text="",
                reason=msg,
                raw=None,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            )
        except Exception as exc:  # noqa: BLE001
            return OllamaChatResult(
                ok=False,
                text="",
                reason=str(exc),
                raw=None,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            )
        elapsed = (time.perf_counter() - t0) * 1000.0
        if not isinstance(payload, dict):
            return OllamaChatResult(
                ok=False,
                text="",
                reason="unexpected Ollama response type",
                raw=None,
                elapsed_ms=elapsed,
            )
        text = extract(payload)
        if not text:
            return OllamaChatResult(
                ok=False,
                text="",
                reason="empty model response",
                raw=payload,
                elapsed_ms=elapsed,
            )
        return OllamaChatResult(
            ok=True,
            text=text,
            reason="ok",
            raw=payload,
            elapsed_ms=elapsed,
        )


def _extract_chat_text(payload: dict[str, Any]) -> str:
    msg = payload.get("message") or {}
    if isinstance(msg, dict):
        return str(msg.get("content") or "").strip()
    return ""


def _extract_generate_text(payload: dict[str, Any]) -> str:
    return str(payload.get("response") or "").strip()


def health_check(
    base_url: str = DEFAULT_BASE_URL,
    model: str = DEFAULT_MODEL,
    timeout_seconds: float = 5.0,
) -> OllamaHealth:
    """Module helper: health without constructing a long-lived client. Never raises."""
    try:
        client = OllamaClient(
            base_url=base_url, model=model, timeout_seconds=timeout_seconds
        )
    except ValueError as exc:
        return OllamaHealth(ok=False, detail=str(exc), models=[])
    return client.health()
