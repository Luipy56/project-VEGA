# VEGA 0.0.107 — Human acceptance checklist

Do **not** auto-deploy over accepted 0.0.106. Listen on the `wt/conversational-ux-107` worktree / staged build only.

## Voice quality (must remain)

- [ ] English Qwen3-TTS still uses approved `excerpt_01` reference (unchanged model).
- [ ] No obvious quality / latency regression vs 0.0.106 for a short EN sentence.

## Phantom speech

- [ ] Multi-sentence answer: no audible stray “else” / “qwen” between sentences.
- [ ] If heard again: enable `[tts] debug = true` or `VEGA_TTS_DEBUG=1`, reproduce, attach `logs/tts-debug/.../chunks.jsonl` (no mic audio).

## Spoken-first English

- [ ] “Vega, ¿qué es Docker?” → concise **English** spoken answer (not a tutorial).
- [ ] Spanish STT / typed Spanish still routes tools and commands correctly.
- [ ] English Qwen3 voice used (not Spanish macOS voice) for those replies.
- [ ] “Explain further” / “Tell me more” yields a longer answer (not silence from the speech wall).

## Acknowledgments

- [ ] Fast factual question: **no** “On it.” before the answer.
- [ ] Maestro / investigate request: short contextual English ack, not duplicated.

## Mascot lifecycle

- [ ] After text finishes, mascot stays in processing/synthesizing until audio starts.
- [ ] Speaks during audible playback; returns to listening/idle only after playback ends.
- [ ] Cancel mid-speech recovers listening for the next turn.

## Companion

- [ ] Companion Mode still tracks the same speaking/synth busy signals (no stuck idle).
