# VEGA 0.0.87 — Incremental responses

## API choice

Installed Pydantic AI exposes `Agent.run_stream_events()`.

VEGA uses that API, not `run_stream()`.

`run_stream()` can treat an early text part as final and skip later tool calls. `run_stream_events()` keeps the full tool lifecycle and ends with `AgentRunResultEvent`.

Synchronous callers still work: `orchestrate_pydantic_ai_query(..., stream=False)` uses `run_sync()`. Default is `stream=True`.

## Event contract

RAM-only events in `context/response_events.py`:

- `turn.started`
- `assistant.acknowledgement`
- `assistant.text.delta`
- `tool.started`
- `tool.completed`
- `tool.failed`
- `turn.completed`
- `turn.cancelled`
- `turn.failed`

Each event carries `conversation_id`, `turn_id`, and `epoch`. Stale epochs are ignored.

Acknowledgements are deterministic ("I'll check that with Maestro.") and never claim that a tool already ran.

## GUI

`CommandService.get_orch_progress()` merges the stream snapshot.

`VegaApi.get_response_progress()` returns `streamed_text`, `ack`, tool fields, and `ttft_ms`.

`ui_assets/app.js` shows live text while phase is `streaming`, `acknowledging`, or `tool`.

Mascot files are untouched.

## Cancellation / New Conversation

`reset_pydantic_ai_session` and `new_conversation` clear the stream state. Late deltas from a previous epoch do not update the panel. Cancel requests a Pydantic `CancellationToken`; accepted Maestro work is not cancelled remotely.

## TTS

The event stream is suitable for a later spoken consumer. This release does not synthesize audio.
