# VEGA 0.0.124 RCA - Message Queue speech wait skipped

## Evidence (run_id dfbe77f9a344, app 0.0.123)

- Every turn: `speech_started` then `speech_finished` with `wait_result=skipped` within ~1ms.
- Example: request `75999c28a92b` execution_finished 20:21:38.937, speech_finished skipped 20:21:38.940, turn_completed 20:21:38.942.
- TTS continued asynchronously; later `tts.stale_epoch_dropped` (e.g. item_epoch 15 vs live_epoch 16 at 20:26:12).
- All 16 enqueues reported `started=true` because prior turns completed without waiting for audio.

## Exact skip conditional

`context/message_queue.py` `wait_associated_speech`:

```python
if not tts_enabled():  # NO prompt_config
    return "skipped"
```

`context/tts_local.py` `tts_enabled()`:

- Env `VEGA_TTS` unset
- `prompt_config` is None
- Returns **False**

Meanwhile GUI/SpeechScheduler call `tts_enabled(self.service.config.raw)` / `tts_enabled(prompt_config)` and TTS is enabled. MQ used the bare call.

## Ownership map

| Component | Role |
|-----------|------|
| `MessageQueue` (Python worker) | FIFO dispatch; must hold turn until drain |
| `CommandService.process_text` | Agent/LLM/tools |
| `SpeechScheduler` (per turn in pydantic_ai_backend) | Owns enqueue + `mark_speech_turn_complete`; shares global `get_speech_queue()` |
| `SpeechQueue` | Synthesis/playback; epoch isolation; now per-epoch drain Future |

`speech.complete()` / `mark_speech_turn_complete` only means no more chunks will be enqueued, not playback finished. Playback completion is `turn_finished` / drain Future.

## Fix

1. `SpeechQueue.wait_turn_drain(epoch)` resolves when playback drains or cancel/silent.
2. `Api._mq_wait_speech` passes `prompt_config=self.service.config.raw`.
3. Never report `skipped` for enabled TTS; use explicit silent reasons.

## Content (Docker/Assembly) - separate

Same run: first 12 turns `pydantic_ai.literal_say` (answer_len ~= query_len). Last four (~29-31 char inputs) entered normal Qwen (`answer` tool) with 178-357 char outputs. Unexpected spoken content is LLM output, not FIFO/TTS delivery. Enable `VEGA_MQ_TEXT_TRACE=1` for correlated input/output text next session.
