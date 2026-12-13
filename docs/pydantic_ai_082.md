# VEGA 0.0.82 — Pydantic AI is the default backend

## Effective default

```toml
[agent]
backend = "pydantic_ai"
```

If `[agent] backend` is omitted, `agent_backend_name` also returns `pydantic_ai`.

## Overrides (still win)

```bash
VEGA_AGENT_BACKEND=agent_local
# or
VEGA_AGENT_BACKEND=ollama_structured
```

```toml
[agent]
backend = "agent_local"
```

## Rollback

1. Set `[agent] backend = "agent_local"` in `config.toml` (or `ollama_structured`).
2. Unset `VEGA_AGENT_BACKEND`, or set it to the same value.
3. Relaunch VEGA. No data migration; Agent Local / structured sessions are unused RAM, not deleted.

Do not remove the other backend implementations.
