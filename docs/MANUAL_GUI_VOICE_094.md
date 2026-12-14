# Manual Aqua acceptance — VEGA 0.0.94 self-listening protection

Use **MacBook speakers** (not headphones). Headphones hide the echo path this release protects.

## Preconditions

1. Tree at `0.0.94` on homemac (`project-VEGA`).
2. Settings → Input → **Speak replies** ON (`[tts] enabled = true`).
3. Always Listening ON (Apple Speech).
4. Confirm `[tts] self_listening_protection = true` and `listening_resume_delay_ms = 400`.

## Procedure

1. **Baseline (TTS off)**  
   Disable Speak replies. Say `VEGA qué hora es`. Command should fire. Re-enable Speak replies.

2. **Gate during speech**  
   Ask a question that produces a spoken answer. While VEGA is speaking, say `VEGA cancela` or `VEGA open Safari` toward the mic. No new command / Maestro / Laya turn should start from the echo or from your overlapping speech (half-duplex: barge-in is not supported).

3. **Own wake word**  
   If the spoken answer contains `VEGA` / `JARVIS` (or play a short reply that does), Always Listening must not activate a command from that transcription alone.

4. **Resume after delay**  
   After speech finishes, wait ~0.5 s, then say `VEGA hola`. Command should fire normally.

5. **Cancel**  
   Start a long spoken answer; cancel from the UI. Listening should accept a wake command shortly after cancel.

6. **New Conversation**  
   While or just after speech, choose New Conversation, then say `VEGA status`. Must not replay a stale echoed command from the previous turn.

7. **TTS off regression**  
   Disable Speak replies. Always Listening behavior must match pre-0.0.94 (no permanent mute).

## Pass criteria

- No self-triggered loops from speaker echo.
- Listening works before and after playback.
- No claim of acoustic echo cancellation.

## Limitations

- User cannot interrupt VEGA by voice while it is speaking.
- Not AEC / not full-duplex.
