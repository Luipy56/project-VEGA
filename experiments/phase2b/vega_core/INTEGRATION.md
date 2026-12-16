# Proposed integration and manual UAT (not executed in 2B.1)

Wait for review before live testing or product integration.

## Integration sketch (future)

1. Keep existing MQ → Laya fast path unchanged.
2. For generative turns, call `VegaCore.turn` with `ollama_client.chat` provider.
3. Route `speech`/`display` into existing SpeechScheduler / GUI panels.
4. Preserve TTS Reference B, MQ drain fixes, Preview/Execute, cancel/epoch.
5. Do **not** replace pydantic path until a dedicated integration GO.
6. Maestro operations remain postponed.

## Manual UAT checklist (future)

- [ ] Conversational recall + corrections (EN/ES input, EN speech)
- [ ] Ambient color without wake; typed without wake
- [ ] Praise memory vs real Mac RAM → `system_status` only for explicit hardware ask
- [ ] Speech/display split; display-only; action-only; `{}`
- [ ] Invalid model JSON never reaches TTS
- [ ] Cancel mid-turn drops stale results
- [ ] Compare latency/feel vs baseline `vega-v1-baseline-memory-1` subjectively

## Offline vs live data classes

| Class | Meaning |
| --- | --- |
| `fixture_response` / `uat_replay_fixture` | Deterministic JSON supplied by tests |
| `synthetic_growth` | Generated volume for budget measurements |
| `example_outgoing_not_sent` | Documented Ollama payload shape |
| `measured_provider` | Reserved for future live `/api/chat` usage |
