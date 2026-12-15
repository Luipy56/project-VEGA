# Phantom speech RCA — VEGA 0.0.107

## Symptom

Occasional audible fragment resembling "else" or "qwen" before / between sentences, not shown in Aqua text.

## Path audited

1. Qwen3.5 stream → `SpeechSafeState` / `strip_for_speech` / sentence split  
2. `SpeechScheduler._enqueue` → `SpeechQueue` → `Qwen3TTSBackend.speak`  
3. Acknowledgement path (`cheap_acknowledgement`) — previously hardcoded `"On it."` (not "else")  
4. Exact TTS string vs generated wav (new opt-in debug)

## Findings

- **Not fixed by system-prompt guesswork.**  
- Hardcoded ack was `"On it."` / `"Let me explain."` — unlikely to produce "else"/"qwen", but did cause redundant pre-answer speech on simple questions.  
- Stream/sentence boundaries can emit **very short / orphan tokens** after Markdown/list stripping; a lone `else` (stream artifact) or model-name token must never reach TTS.  
- Acoustic hallucination by Qwen3-TTS remains possible for short odd fragments; evidence path added rather than changing `excerpt_01` / model settings.

## Correction (smallest safe)

- `sanitize_tts_utterance()` drops empty, punctuation-only, lone `else`, and `qwen*` orphans before enqueue / synth.  
- Opt-in `VEGA_TTS_DEBUG=1` or `[tts] debug = true` writes `logs/tts-debug/<day>/<turn_id>/chunks.jsonl` (+ wav copies). **Never records microphone.**

## Reproduction status

Not reliably reproduced in automated tests without the live model. Regression coverage asserts sanitizer rejects phantom tokens. Human checklist covers multi-sentence listen with debug capture if it returns.

## Mitigations if acoustic hallucination confirmed

1. Capture debug wav + exact input text for the chunk.  
2. Prefer longer sentence batches (already raised soft caps; long-form bypass for "tell me more").  
3. Only then consider synthesis parameter changes — **not** done in 0.0.107 (model frozen).
