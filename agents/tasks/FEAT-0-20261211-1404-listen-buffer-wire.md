# FEAT-0-20261211-0002-listen-buffer-wire

## GitHub Issue
- **Number:** 0
- **Title:** Opt-in: record Always Listening finals into context buffer
- **URL:**
- **Labels:** `phase2,context,2a,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (queued)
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
- [ ] Opt-in checked **before** every append; enabled=false ⇒ zero buffer growth
- [ ] Partials never recorded; only finalized `final` / equivalent endpoint once
- [ ] Wake and non-wake finals may be recorded when enabled; actuation still uses stripped command only
- [ ] Engine field stamped; engine switch does not double-append the same utterance
- [ ] Dedupe window honored across Apple rapid finals
- [ ] smoke_ui_launch still OK
- [ ] No fragment text in default logs

## Sentinel review (2026-12-11)
- Do not promote until 0004 (privacy Settings) is done so consent UI exists before the wire.


## Testing instructions (020)
1. Unit tests for record-on-final / no-record when disabled
2. `./scripts/smoke_ui_launch.sh`
3. Manual optional: enable in config, speak without VEGA, inspect buffer via tiny debug helper or unittest with injected clock


## Status
| Phase | Status |
|-------|--------|
| Created | ready (queued) |
| Development | |
| Testing | |
| Closed | |
