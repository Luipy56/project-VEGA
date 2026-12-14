# VEGA 0.0.90 — Real voice experience

## What changed

- ES/EN voice routing via installed macOS voices (`voice_es=Mónica`, `voice_en=Samantha` by default).
- Timing fields: `ack_ms`, `first_safe_text_ms`, `first_say_start_ms`, `speech_completed_ms`, generation wall time.
- Long-answer spoken budget (default 4 sentences / 480 chars) without a second LLM.
- Ack line is not re-queued when the final answer repeats it.

## Validation

- Script: `scripts/eval_voice_experience_090.py` (real `say`, mocked VEMA).
- Artifact: `artifacts/pydantic_ai_090/voice_experience.json`
- Human Aqua checklist: `artifacts/pydantic_ai_090/MANUAL_GUI_VOICE.md`

## Limitation

`first_say_start_ms` is `say` process start. It is not a calibrated measurement of first audible sample at the speaker.
