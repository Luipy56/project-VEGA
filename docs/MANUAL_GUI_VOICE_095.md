# Manual Aqua acceptance — VEGA 0.0.95 self-listening (speakers)

**Human acceptance is pending until this procedure passes on MacBook speakers.**

Do not use headphones (hides the echo path).

## Preconditions

1. Tree `0.0.95` (`project-VEGA`).
2. Speak replies ON for the test only (`[tts] enabled=true`). Product default remains off.
3. Always Listening ON (Apple).
4. `self_listening_protection=true`, `listening_resume_delay_ms=400`.

## Procedure

1. Ask for a spoken answer that includes the word **VEGA** (or a long multi-sentence reply).
2. While VEGA speaks, and for ~2 s after the last audible word, do not intentionally command it.
3. Confirm Always Listening does **not** fire a new wake/command from the echo (check UI / logs for `listening_gate.transcription_dropped` and `listening_gate.recognition_flushed`).
4. After speech fully ends, wait ~1 s, then say `VEGA hola`. Command should fire (fresh session).
5. Repeat with a multi-sentence streamed answer (gaps between fragments).
6. Cancel mid-speech; confirm listening recovers.
7. New Conversation during/after speech; confirm no stale echoed command.
8. Disable Speak replies; confirm Always Listening matches pre-TTS behavior.

## Pass / fail

- Fail if any echoed VEGA/JARVIS line becomes a user command.
- Pass only after steps 1–8 on **speakers**.
- Do not claim the bug fixed from unit tests alone.

## Tradeoff (documented)

At TTS turn end VEGA soft-restarts Apple recognition **once** (`stop`/`start` on the helper). That bumps `session_id` so delayed echo finals are discarded. It is not a per-fragment restart.
