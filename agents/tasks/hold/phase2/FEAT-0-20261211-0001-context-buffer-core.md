# FEAT-0-20261211-0001-context-buffer-core

## GitHub Issue
- **Number:** 0
- **Title:** Add RAM temporal context buffer with expire and clear
- **URL:**
- **Labels:** `phase2,context,2a,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (hold — awaiting promote)
- **Generated:** 2026-12-11T12:30Z
- **Priority:** P0
- **Assigned Agent:** `010-feature-coder` → `020-test` → `030` → `040`
- **Depends on:** none
- **Source:** Human Sentinel brief (2026-12-11) — Phase 2 Temporal Context
- **Version at dump:** `0.0.18`
- **Sentinel watch:** `sentinel-vega-phase2-20261211`

## Research
- See `docs/phase2_sentinel_plan.md` and `docs/phase2_temporal_context.md`.

## What's wrong / Why
Phase 2 needs an isolated buffer module before touching listen/.

## One-sentence diff
Add RAM temporal context buffer with expire and clear.

## Plan (010)
**Root cause / approach:** New package `context/` with `TemporalFragment` (ts, text, engine, segment_id) and `TemporalBuffer` (append, expire older than retention, clear, list). Config keys under `[context]` in `config.toml` (enabled default false, retention_seconds=1800, segment_gap_seconds=8, dedupe_seconds=1.5) loaded but not wired to listen yet.


**Files (likely):**
- `context/__init__.py`
- `context/buffer.py`
- `config.toml` `[context]` section
- `tests/test_context_buffer.py`


**Skills / docs to skim:**
- `AGENTS.md`, `docs/phase2_sentinel_plan.md`, `docs/phase2_temporal_context.md`
- `docs/stability_audit.md` (do not break Always Listening)

**Out of scope:** Maestro 2C; embeddings; disk persistence; cloud LLM; changing wake matching rules; implementing later FEATs in this same PR.

## Acceptance Criteria
- [ ] Unit tests cover append, expire, clear, segment boundary on gap, dedupe window
- [ ] Default `enabled=false` in config
- [ ] No listen/manager changes in this FEAT
- [ ] Existing unittest suite still green


## Testing instructions (020)
1. `.venv/bin/python -m unittest tests.test_context_buffer tests.test_core -q`
2. FAIL if buffer writes to disk or logs fragment text at INFO


## Status
| Phase | Status |
|-------|--------|
| Created | ready (hold) |
| Development | |
| Testing | |
| Closed | |
