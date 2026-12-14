# VEGA 0.0.90 — Manual Aqua GUI voice checklist

Automated checks can start `say` and measure process timing. They cannot certify how it sounds.

## Enable TTS for one session

1. In `config.toml` set:

```toml
[tts]
enabled = true
voice_en = "Samantha"
voice_es = "Mónica"
grace_ms = 900
```

Or export `VEGA_TTS=1` before launching the GUI.

2. Restart the VEGA Aqua app so `config.raw` reloads.
3. Keep VEMA mocked / dry for this pass (`VEGA_VEMA_MOCK=1` if needed). Do not create live Maestro work.

## Cases

1. **Fast English** — type: `Say hello in one short sentence.`
   - Expect: little or no spoken ack; answer spoken once; UI stays clickable.
2. **Slow English** — type: `In three short paragraphs, explain what a reverse SSH tunnel is.`
   - Expect: one ack such as `Let me explain.` then ordered sentence fragments before the full text finishes when possible.
3. **Spanish** — type: `Explica en una frase qué es un túnel SSH.`
   - Expect: `Mónica` (or configured `voice_es`), not Samantha.
4. **Cancel** — start a long answer, press Cancel while speaking.
   - Expect: `say` stops; queue clears.
5. **New Conversation** — start speech, then New Conversation.
   - Expect: old fragments do not continue.

## Record

For each case note: ack heard (yes/no), first speech before/after final text, wrong language voice (yes/no), repeats (yes/no), UI freeze (yes/no).

## Disable again

Set `[tts] enabled = false` (default) after the listen pass.
