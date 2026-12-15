"""Force Ollama native ``think=false`` for Qwen3.5 via chat.completions patch.

The OpenAI-compatible ``/v1/chat/completions`` path on current Ollama builds
often keeps Qwen3.5 thinking enabled and can leave ``content`` empty or
mis-route tags into text. Native ``/api/chat`` with ``think: false`` returns
clean content (including when tools are declared). This module rewrites
outbound chat.completions calls to that native endpoint.
"""

from __future__ import annotations

import json
from typing import Any, AsyncIterator


class _NativeChatStream:
    """Async context manager + iterator matching OpenAI stream shape."""

    def __init__(self, source: AsyncIterator[Any]) -> None:
        self._source = source
        self._aiter: AsyncIterator[Any] | None = None

    async def __aenter__(self) -> "_NativeChatStream":
        self._aiter = self._source.__aiter__()
        return self

    async def __aexit__(self, *exc: object) -> None:
        aclose = getattr(self._source, "aclose", None)
        if callable(aclose):
            await aclose()

    def __aiter__(self) -> "_NativeChatStream":
        return self

    async def __anext__(self) -> Any:
        if self._aiter is None:
            self._aiter = self._source.__aiter__()
        return await self._aiter.__anext__()


def _root_from_client(client: Any) -> str:
    base = str(getattr(client, "base_url", "") or "").rstrip("/")
    if base.endswith("/v1"):
        return base[:-3]
    return base or "http://127.0.0.1:11434"


def _messages_to_native(messages: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages or []:
        if isinstance(m, dict):
            role = str(m.get("role") or "user")
            content = m.get("content")
            tool_calls = m.get("tool_calls")
            tool_name = m.get("name")
            tool_call_id = m.get("tool_call_id")
        else:
            role = str(getattr(m, "role", "user") or "user")
            content = getattr(m, "content", None)
            tool_calls = getattr(m, "tool_calls", None)
            tool_name = getattr(m, "name", None)
            tool_call_id = getattr(m, "tool_call_id", None)
        if isinstance(content, list):
            texts = []
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text":
                    texts.append(str(part.get("text") or ""))
                elif isinstance(part, str):
                    texts.append(part)
            content = "".join(texts)
        item: dict[str, Any] = {"role": role, "content": str(content or "")}
        if tool_calls:
            item["tool_calls"] = tool_calls
        if tool_name:
            item["name"] = tool_name
        if tool_call_id:
            item["tool_call_id"] = tool_call_id
        out.append(item)
    return out


def _tools_to_native(tools: Any) -> list[dict[str, Any]] | None:
    if not tools:
        return None
    out: list[dict[str, Any]] = []
    for t in tools:
        if isinstance(t, dict):
            out.append(t)
        else:
            # pydantic/openai tool objects
            try:
                out.append(t.model_dump(exclude_none=True))  # type: ignore[attr-defined]
            except Exception:
                out.append(dict(t))  # type: ignore[arg-type]
    return out or None


def install_ollama_think_off(client: Any) -> bool:
    """Patch ``client.chat.completions.create`` once. Return True if installed."""
    if getattr(client, "_vega_think_off_installed", False):
        return False
    completions = client.chat.completions
    orig = completions.create
    http = client._client

    async def create_openai_think_false(*args: Any, **kwargs: Any) -> Any:
        extra = dict(kwargs.get("extra_body") or {})
        extra["think"] = False
        options = dict(extra.get("options") or {})
        extra["options"] = options
        kwargs = dict(kwargs)
        kwargs["extra_body"] = extra
        return await orig(*args, **kwargs)

    async def create_native(*args: Any, **kwargs: Any) -> Any:
        from openai.types.chat import ChatCompletion, ChatCompletionChunk
        from openai.types.chat.chat_completion import Choice
        from openai.types.chat.chat_completion_message import ChatCompletionMessage

        model = kwargs.get("model")
        messages = _messages_to_native(list(kwargs.get("messages") or []))
        stream = bool(kwargs.get("stream"))
        tools = _tools_to_native(kwargs.get("tools"))
        extra = dict(kwargs.get("extra_body") or {})
        options = dict(extra.get("options") or {})
        if "num_predict" not in options:
            for key in ("max_tokens", "max_completion_tokens"):
                if kwargs.get(key) is not None:
                    try:
                        options["num_predict"] = int(kwargs[key])
                        break
                    except (TypeError, ValueError):
                        pass
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": stream,
            "think": False,
            "options": options,
        }
        if tools:
            body["tools"] = tools
        root = _root_from_client(client)
        url = f"{root}/api/chat"

        try:
            if not stream:
                resp = await http.post(url, json=body)
                resp.raise_for_status()
                data = resp.json()
                msg = data.get("message") or {}
                content = str(msg.get("content") or "")
                tool_calls = msg.get("tool_calls")
                if not content.strip() and not tool_calls:
                    return await create_openai_think_false(*args, **kwargs)
                message_kwargs: dict[str, Any] = {
                    "role": "assistant",
                    "content": content or None,
                }
                if tool_calls:
                    # Keep OpenAI-shaped tool calls when native returns them.
                    message_kwargs["tool_calls"] = tool_calls
                return ChatCompletion(
                    id="vega-native",
                    choices=[
                        Choice(
                            index=0,
                            finish_reason="tool_calls" if tool_calls else "stop",
                            logprobs=None,
                            message=ChatCompletionMessage(**message_kwargs),
                        )
                    ],
                    created=0,
                    model=str(model or ""),
                    object="chat.completion",
                )

            async def _gen():
                async with http.stream("POST", url, json=body) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line:
                            continue
                        try:
                            data = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        msg = data.get("message") or {}
                        piece = str(msg.get("content") or "")
                        # Ignore native thinking field completely.
                        if piece:
                            yield ChatCompletionChunk.model_validate(
                                {
                                    "id": "vega-native",
                                    "choices": [
                                        {
                                            "index": 0,
                                            "delta": {
                                                "content": piece,
                                                "role": "assistant",
                                            },
                                            "finish_reason": None,
                                        }
                                    ],
                                    "created": 0,
                                    "model": str(model or ""),
                                    "object": "chat.completion.chunk",
                                }
                            )
                        # Streaming tool_calls (rare for short voice turns) - fall through
                        # by emitting nothing extra; tool turns usually need non-stream.
                        if data.get("done"):
                            yield ChatCompletionChunk.model_validate(
                                {
                                    "id": "vega-native",
                                    "choices": [
                                        {
                                            "index": 0,
                                            "delta": {},
                                            "finish_reason": "stop",
                                        }
                                    ],
                                    "created": 0,
                                    "model": str(model or ""),
                                    "object": "chat.completion.chunk",
                                }
                            )
                            break

            return _NativeChatStream(_gen())
        except Exception:
            # Any native failure → OpenAI path with think=false best-effort.
            return await create_openai_think_false(*args, **kwargs)

    completions.create = create_native  # type: ignore[method-assign]
    client._vega_think_off_installed = True
    return True
