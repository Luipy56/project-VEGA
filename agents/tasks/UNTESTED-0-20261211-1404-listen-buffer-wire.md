# FEAT-0-20261211-0002-listen-buffer-wire

## GitHub Issue
- **Number:** 0
- **Title:** Opt-in: record Always Listening finals into context buffer
- **URL:**
- **Labels:** `phase2,context,2a,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `untested` (implementation complete)
- **Generated:** 2026-12-11T12:30Z
- **Priority:** P0
- **Assigned Agent:** `010-feature-coder` → `020-test` → `030` → `040`
- **Depends on:** FEAT-0-20261211-0001 and FEAT-0-20261211-0004
- **Source:** Human Sentinel brief (2026-12-11) — Phase 2 Temporal Context
- **Version at dump:** `0.0.19`
- **Sentinel watch:** `sentinel-vega-phase2-20261211`

## Queue (operator 2026-12-11)

- Promoted with the rest of Phase 2 hold → active `agents/tasks/` queue.
- Process **one FEAT at a time** in filename order (`1401` … `1406`).
- Do **not** start this FEAT if an earlier `FEAT-0-20261211-14xx-*.md` still exists (not yet WIP/UNTESTED/CLOSED).
- Respect `Depends on` in Meta.

## Research
- See `docs/phase2_sentinel_plan.md` and `docs/phase2_temporal_context.md`.

## What's wrong / Why
Finals without wake are currently discarded for memory; need opt-in capture beside wake gate.

## One-sentence diff
Opt-in: record Always Listening finals into context buffer.

## Plan (010)
**Root cause / approach:** In `listen/manager.py`, after a non-empty final transcript, if `context.enabled`, call buffer.record. Do not change wake activation or `on_command`. Partials never recorded. Engine switch must not duplicate incorrectly (finals only).


**Files (likely):**
- `listen/manager.py`
- `main.py` / `ui.py` wiring to construct shared buffer if needed
- `tests/` for manager record hook (mock buffer)


**Skills / docs to skim:**
- `AGENTS.md`, `docs/phase2_sentinel_plan.md`, `docs/phase2_temporal_context.md`
- `docs/stability_audit.md` (do not break Always Listening)

**Out of scope:** Maestro 2C; embeddings; disk persistence; cloud LLM; changing wake matching rules; implementing later FEATs in this same PR.

## Acceptance Criteria
- [x] Opt-in checked **before** every append; enabled=false ⇒ zero buffer growth
- [x] Partials never recorded; only finalized `final` / equivalent endpoint once
- [x] Wake and non-wake finals may be recorded when enabled; actuation still uses stripped command only
- [x] Engine field stamped; engine switch does not double-append the same utterance
- [x] Dedupe window honored across Apple rapid finals
- [x] smoke_ui_launch still OK
- [x] No fragment text in default logs

## Sentinel review (2026-12-11)
- Do not promote until 0004 (privacy Settings) is done so consent UI exists before the wire.


## Implementation notes (010 — 2026-12-11)
- `AlwaysListenManager` accepts optional shared `context_buffer` (`TemporalBuffer`).
- On non-empty `final` / `endpoint` (never `partial`), calls `buffer.append(text, engine=self.engine)` before wake evaluation. `append` no-ops when `enabled=false` and applies dedupe.
- Cross-engine event filter already drops stale Apple↔Whisper finals; engine stamp uses manager `engine` (`apple` / `whisper`).
- `ui.py` passes the same `TemporalBuffer` instance used by Settings into the manager.
- Wake / `on_command` still receive stripped command only; buffer keeps full final text.
- Append failures are logged with `text_len` only (no fragment body) and do not break actuation.
- GitHub issue #0 missing — could not add `agent:wip` / issue comment.

## Testing instructions (020)
1. `.venv/bin/python -m unittest tests.test_listen_buffer_wire tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order tests.test_engine_switch tests.test_recovery -q`
2. FAIL if partials are recorded, or if `enabled=false` still grows the buffer
3. FAIL if wake command is not stripped (buffer may hold full text; `on_command` must get stripped)
4. `./scripts/smoke_ui_launch.sh`
5. Optional manual: enable context in Settings, speak without VEGA, confirm fragment_count via Settings / `get_context_settings`

### 010 self-check (2026-12-11)
- Step 1: OK (`Ran 44 tests`)
- Smoke UI: OK (`SMOKE OK: UI launched without Cocoa abort`)
- No fragment text at INFO on append path (covered by unit test + buffer DEBUG-only)

## Status
| Phase | Status |
|-------|--------|
| Created | ready (queued) |
| Development | done 2026-12-11 |
| Testing | |
| Closed | |
