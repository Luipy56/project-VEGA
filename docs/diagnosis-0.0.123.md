# VEGA 0.0.123 - Acceptance failure diagnosis (0.0.122)

## Human observations

- Queue Remove control flickered / disappeared.
- Five identical queued requests produced only the last audible reply.
- Qwen answered Spanish "cinco" (English-only policy).

## What the logs show (run_id 82c4bd87ffa2, 19:33)

Five unique MQ request IDs were enqueued and all five LLM turns completed:

| # | mq_request_id | result_len | speech epoch |
|---|---------------|------------|--------------|
| 1 | 1f0cef8dd853 | 3 | 1 |
| 2 | 381232a82585 | 3 | 2 |
| 3 | 28969d1030b7 | 4 | 3 |
| 4 | e2041b7d8498 | 6 | 4 |
| 5 | 91c816c408df | 5 | 5 |

Answer lengths match Spanish number words (uno/dos/tres/cuatro/cinco), not dropped queue items.

## Missing audio root cause

1. `wait_associated_speech` treated `speech_turn_complete` as finished.
2. That flag means "no more chunks will be enqueued", not "playback finished".
3. MQ dispatched the next turn within ~3ms of `submit.done`.
4. Each new turn called `configure_turn` and bumped SpeechQueue epoch.
5. Prior synth finished as `tts.stale_epoch_dropped` (item_epoch 1 vs live_epoch 5).
6. Only epoch 5 played (`tts.chunk_timeline` play_s≈1.4s).

The queue did not drop four requests. It raced past speech.

## GUI Remove flicker

Panel visibility used a busy gap between turns (`active=None` before next pop) and rebuilt Remove DOM every poll. Fixed with atomic handoff + `has_work` + stable list updates.

## English-only (separate)

Policy already requires English (`context/prompts/pydantic_ai.md` + `resolve_english_prose`). Short Spanish number words slipped through in this session. Not mixed into MQ execution fix. Follow-up: tighten short-token language detection / recovery for number words.
