---
## Closing summary (TOP)

- **What happened:** Phase 2 FEAT 0002 (Always Listening finals → TemporalBuffer wire) was implemented and tester-verified.
- **What was done:** Opt-in recording of non-empty finals into a shared `TemporalBuffer` from `AlwaysListenManager`, with privacy-safe logging and wake actuation still using stripped commands only.
- **What was tested:** 44 unit tests PASS (wire/partials/disabled/wake-strip/dedupe/engine) and `smoke_ui_launch` OK (no Cocoa abort).
- **Why closed:** All acceptance criteria and testing instructions passed.
- **Closed at (UTC):** 2026-12-11 13:24
---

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
| Testing | done 2026-12-11T13:23:58Z PASS |
| Closed | pending 030 |

## Test report
1. **Date/time (UTC):** start 2026-12-11T13:23:50Z — end 2026-12-11T13:23:58Z. Log window: `logs/vega.log` ~14:23:51–14:23:53 local (+01).
2. **Environment:** local macOS; branch `main`; venv `.venv`; no Docker / no `BASE_URL`.
3. **What was tested:** Always Listening finals → TemporalBuffer wire (opt-in, partials, wake strip, dedupe/engine, smoke UI) per Testing instructions.
4. **Results:**
   - Unit suite (`test_listen_buffer_wire` + core/guards/wake/ui/engine_switch/recovery): **PASS** — `Ran 44 tests in 0.024s` OK
   - Partials never recorded / `enabled=false` zero growth: **PASS** — `test_partials_never_recorded`, `test_disabled_buffer_does_not_grow`
   - Wake strip (`on_command` stripped; buffer may keep full text): **PASS** — `test_wake_final_recorded_but_command_is_stripped`
   - Dedupe / engine stamp / no double-append: **PASS** — dedicated wire tests OK
   - No fragment body in default append-failure logs: **PASS** — `test_no_info_logs_fragment_text`; log uses `text_len` only
   - `./scripts/smoke_ui_launch.sh`: **PASS** — `SMOKE OK: UI launched without Cocoa abort (exit=0)`
5. **Overall:** **PASS**
6. **Product owner feedback:** Opt-in buffer wire behaves as specified: finals only when enabled, wake path still stripped for actuation, and append failures stay privacy-safe (`text_len`). Ready for closing review; optional Settings fragment_count manual check not required for this pass.
7. **URLs tested:** N/A — no browser
8. **Relevant log excerpts:**
```
{"ts": "2026-12-11T14:23:53.163+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 20922, "version": "0.0.26"}
{"ts": "2026-12-11T14:23:53.232+01:00", "level": "WARNING", "component": "always", "event": "context.append_failed", "pid": 20937, "error": "boom", "engine": "apple", "text_len": 14}
{"ts": "2026-12-11T14:23:53.232+01:00", "level": "INFO", "component": "always", "event": "wake.activated", "pid": 20937, "command_len": 9, "engine": "apple"}
```
