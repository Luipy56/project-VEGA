# Phase 2A report — unified recent memory + Mac routing

Branch: `vega/v1-phase1-memory` (no merge / deploy / production).

## What changed

1. **Ambient** — removed `needs_historical_context` hard gate in `_ambient_model_user_text`. When TemporalBuffer is enabled and non-empty, `_initial_pack` always supplies bounded **recent** context; recall/time cues still upgrade to hybrid/near. Retention, privacy, dedupe, Clear unchanged.

2. **Request-only injection** — verified Pydantic AI 2.81 stores assembled ambient in Conversation if passed to `run`/`run_sync`. Prefer native `Hooks(before_model_request=…)`. Production now:
   - `agent.run_sync/stream(cleaned)` so Conversation keeps the bare user utterance
   - `deps.transient_model_user_text` holds ambient / HOST_MAC for the current request only
   - hook replaces the latest `UserPromptPart` with new objects (no in-place mutation)

3. **Mac routing** — removed standalone `memoria`/`memory` triggers. Praise like “tienes buena memoria” no longer forces tools. Explicit RAM / Mac / system cues preserved. Selection still uses cleaned only.

4. **Compaction** — `dropped_user_facts` skips AMBIENT_CONTEXT and HOST_MAC_TELEMETRY blobs so maybe_compact cannot promote them into user facts.

## Offline validation

TestModel / mocked provider. Suite: `tests/test_phase2a_unified_memory.py` (+ updated `tests/test_pydantic_ai_ambient.py`). **17/17 + prior phase1 ambient/reliability: 29 OK**.

Key evidence sizes (chars):
- ordinary_gets_recent: cleaned=26 assembled/request=152 dup_in_hist=None
- compaction_facts_filter: cleaned=None assembled/request=None dup_in_hist=None
- compact_ambient_heavy: cleaned=None assembled/request=None dup_in_hist=None
- ambient_red_favorite_color: cleaned=26 assembled/request=152 dup_in_hist=False
- mac_ram_request_only: cleaned=23 assembled/request=4707 dup_in_hist=None
- non_streaming_sync: cleaned=12 assembled/request=138 dup_in_hist=None
- ordinary_unrelated: cleaned=29 assembled/request=163 dup_in_hist=None
- no_ambient_accumulation: cleaned=None assembled/request=None dup_in_hist=None
- streaming_path: cleaned=None assembled/request=143 dup_in_hist=None

## LOC (git diff tracked files)

| File | + | - |
|------|--:|--:|
| context/pydantic_ai_backend.py | 69 | 11 |
| context/conversation_session.py | 14 | 0 |
| context/mac_tool_routing.py | 6 | 3 |
| tests/test_pydantic_ai_ambient.py | 17 | 3 |
| tests/test_phase2a_unified_memory.py | new (~430 LOC) |  |

**Net tracked edit:** +106 / -17 (plus new test file).

## Preserve / not touched

Laya, MQ, wake, TTS Ref B, GUI, auth, model, system prompt, `maybe_compact` kept. No new deps. No live Qwen/TTS. Production VEGA.app untouched.

## Manual UAT (operator)

Use Phase1 Memory launcher on this branch after restart so the new agent/Hooks load.
