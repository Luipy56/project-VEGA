# FEAT-0-20261211-0004-context-privacy-settings

## GitHub Issue
- **Number:** 0
- **Title:** Settings: opt-in context, retention, clear now (EN/ES copy)
- **URL:**
- **Labels:** `phase2,context,2a,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (queued)
- **Generated:** 2026-12-11T12:30Z
- **Priority:** P0
- **Assigned Agent:** `010-feature-coder` → `020-test` → `030` → `040`
- **Depends on:** FEAT-0-20261211-0001 (before listen wire 0002)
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
Privacy must be explicit because non-wake speech is retained temporarily.

## One-sentence diff
Settings: opt-in context, retention, clear now (EN/ES copy).

## Plan (010)
**Root cause / approach:** Settings panel toggles `context.enabled`, retention minutes, Clear context button calling buffer.clear(). Copy warns about other people in the room. Persist via existing config_io patterns. Keep Liquid Glass compact.


**Files (likely):**
- `ui_assets/index.html`, `app.js`, `styles.css`
- `ui.py` / config bridge
- `listen/config_io.py` or equivalent


**Skills / docs to skim:**
- `AGENTS.md`, `docs/phase2_sentinel_plan.md`, `docs/phase2_temporal_context.md`
- `docs/stability_audit.md` (do not break Always Listening)

**Out of scope:** Maestro 2C; embeddings; disk persistence; cloud LLM; changing wake matching rules; implementing later FEATs in this same PR.

## Acceptance Criteria
- [ ] Default shows context off
- [ ] Clear empties buffer immediately
- [ ] Turning context **off** clears the buffer immediately
- [ ] Copy warns about other people in the room (EN and ES)
- [ ] smoke_ui_launch OK; no layout blow-up

## Sentinel review (2026-12-11)
- Promote/implement **before** FEAT 0002 so opt-in UI exists prior to recording wire.


## Testing instructions (020)
1. `./scripts/smoke_ui_launch.sh`
2. Manual: open Settings, toggle, clear


## Status
| Phase | Status |
|-------|--------|
| Created | ready (queued) |
| Development | |
| Testing | |
| Closed | |
