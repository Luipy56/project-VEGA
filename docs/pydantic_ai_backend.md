# Pydantic AI backend

## Default

```toml
[agent]
backend = "pydantic_ai"

[pydantic_ai]
model = "qwen3.5:9b"
base_url = "http://127.0.0.1:11434/v1"
local_only = true
```

This is VEGA's default Qwen backend. Override with `[agent] backend` or `VEGA_AGENT_BACKEND`.

## Behavior

- Model: local Ollama only (`local_only` rejects non-loopback URLs).
- Native tools: `maestro_work`, `maestro_request_status`, `maestro_session_meta`, `maestro_list_sessions`.
- Tool results return into the Pydantic AI agent loop and remain in `message_history`.
- Conversation: in-memory via stored `Conversation` / message history; no durable transcript by default.
- No filesystem/shell/coding tools attached.

## Rollback

`[agent] backend = "agent_local"` or `"ollama_structured"`.

## Package

`pydantic-ai==2.81.0` (see `requirements.txt`).
