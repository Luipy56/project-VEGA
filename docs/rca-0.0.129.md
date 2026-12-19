# RCA 0.0.129 — VEMA confirmation bypass / acceptance failures

## Root causes

1. `safe_session_continuity=false` fell through to **legacy** `maestro_work` that honored model `session_ref` / `force_create`.
2. Aqua merge of `config.local.toml` could enable the flag while docs said “off in config.toml” — effective flag was not surfaced in Settings.
3. `_work_result_is_accepted` treated some confirm payloads as delegated; GUI/speech followed.
4. Confirmation copy could be Spanish; model paraphrase overrode host confirm text for TTS.
5. `force_create` remained in the Pydantic tool schema/docstring.

## Fix

- Flag off ⇒ lock (no `/work`). Flag on ⇒ confirm contract only (no legacy).
- Strip routing knobs; remove `force_create` from tool signature.
- Host English speakable text for confirm/ack; faithful user prompt forwarding.
