# VEGA 0.0.88 — Streaming reliability

## Root cause (0.0.87 length mismatch)

`run_stream_events` emits visible text in two places:

1. `PartStartEvent` with a `TextPart` whose `content` already holds the first characters (often `"Hello"` or a single leading character).
2. Later `PartDeltaEvent` / `TextPartDelta` chunks.

0.0.87 only published `TextPartDelta`. The evaluation joined deltas and compared them loosely to `result.output.strip()`, so `joined_len=1229` vs `final_len=1230` still passed.

## Fix

- Publish `PartStartEvent` text for `TextPart` only (never thinking parts).
- Prefer the reconstructed stream text as the turn answer.
- Cancel via `CancellationToken` plus callable/`Event` cancel signals from the GUI handle.
- Do not commit conversation state after a local cancel.
- Tighten acknowledgements so bare `check` / `project` do not claim Maestro.

## Metrics

Report separately:

- `ack_ms` — deterministic acknowledgement (not model TTFT)
- `first_text_delta_ms` — first LLM-visible text chunk
- tool start / tool completed when tools run
- `total_ms`

## Eval

`scripts/eval_pydantic_ai_streaming.py` → `artifacts/pydantic_ai_088/streaming_reliability.json`

`scripts/gui_streaming_acceptance_088.py` → `artifacts/pydantic_ai_088/gui_acceptance.json`
