# VEGA 0.0.89 — Speech-safe streaming

## Root cause (0.0.88 stream 1430 vs model 190)

`run_stream_events` can emit more than one kind of text-shaped content across a turn:

1. Provisional `TextPart` bytes before Pydantic AI's `FinalResultEvent`
2. Final-answer `TextPart` bytes after `FinalResultEvent`
3. Thinking (must never display/speak)
4. Tool payloads (must never speak)

0.0.88 concatenated every visible `TextPart`/`TextPartDelta` into `streamed_text` and preferred that string as the turn answer, while `model_text` stayed as `result.output` from the completed agent graph. Those channels are not guaranteed equal. The 1430 vs 190 eval row was that divergence: display reconstruction ≠ graph final output.

## Contract

| Channel | Meaning |
|---------|---------|
| `display_text` | FinalResult-gated assistant text for the UI |
| `spoken_text` / speech chunks | Sentence-level fragments authorized for TTS |
| `model_text` | `result.output` (graph final) |

TTS stays off by default (`[tts] enabled=false`, or `VEGA_TTS=0`).

## Adaptive voice

- Fast: final answer inside `grace_ms` → speak it; skip filler ack speech
- Slow: one deterministic `cheap_acknowledgement` before the answer
- Long: queue coherent sentence fragments as they become speech-safe

Backend: local macOS `say` via `context/tts_local.py` (replaceable).
