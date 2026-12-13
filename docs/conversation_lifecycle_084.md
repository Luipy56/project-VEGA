# VEGA 0.0.84 — Pydantic AI conversation lifecycle

Default backend remains `pydantic_ai`. Conversation state is RAM-only and lives for the app process.

## Session

- One conversation per VEGA process.
- Created on the first Pydantic AI turn (`conversation.created`).
- No inactivity timer. The session stays until exit or **New Conversation**.
- Voice `TemporalBuffer` is not the conversation. New Conversation does not clear it and does not stop Always Listening.

## New Conversation

- Menu: **New Conversation**.
- API: `VegaApi.new_conversation()` / `reset_pydantic_ai_session()`.
- Drops local Pydantic `Conversation`, host request-id ledger, and Agent Local chat id.
- Does not cancel Maestro / VEMA work already running remotely.
- Increments a local epoch so an in-flight turn cannot commit after reset (`conversation.stale_result.discarded`).

## Compaction

Configured under `[pydantic_ai]`:

- `num_ctx` — runtime context budget sent to Ollama (`options.num_ctx`). Default `32768`. The Qwen 3.5 9B card lists a much larger window; VEGA does not use that as the live budget.
- `compact_high` — start compacting at this fraction of `num_ctx` (default `0.72`).
- `compact_low` — target after compact (default `0.45`).
- `keep_recent_turns` — keep at least this many recent user/assistant turns.

Host-side compaction (before the next `run_sync`):

1. Estimate tokens as `chars / chars_per_token` (default 4).
2. If over `compact_high`, drop oldest messages until near `compact_low`.
3. Never split a tool-call from its tool-result.
4. Optional local Ollama summary of dropped turns (not used in `VEGA_TEST_MODE`). Summary text is not a source of Maestro request ids.
5. If summarizer or rebuild fails, keep the previous history (`conversation.compaction.failed`).
6. A model or tool error does not wipe the conversation.

Pydantic AI 2.81 `compact=` / native compaction hooks are not enabled on every turn (would add extra model calls). Host compaction is the control plane.

## Authority

The host `RequestLedger` stays the only source of verified Maestro request ids and session refs. Compacted summaries must not invent ids.

## Logs

Component `conversation` writes to `logs/YYYY-MM-DD/agent.jsonl`:

- `conversation.created`
- `conversation.cleared`
- `conversation.turn.started` / `conversation.turn.completed`
- `conversation.compaction.started` / `completed` / `failed`
- `conversation.stale_result.discarded`

Events do not include summary text or secrets.

## Rollback

`[agent] backend = "agent_local"` (or `ollama_structured`). Compaction keys are ignored by those backends.
