# FEAT-0-20261211-0001-context-buffer-core

## GitHub Issue
- **Number:** 0
- **Title:** Add RAM temporal context buffer with expire and clear
- **URL:**
- **Labels:** `phase2,context,2a,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (promoted — awaiting AutoAgent)
- **Generated:** 2026-12-11T12:30Z
- **Priority:** P0
- **Assigned Agent:** `010-feature-coder` → `020-test` → `030` → `040`
- **Depends on:** none
- **Source:** Human Sentinel brief (2026-12-11) — Phase 2 Temporal Context
- **Version at dump:** `0.0.19`
- **Sentinel watch:** `sentinel-vega-phase2-20261211`

## Research
- See `docs/phase2_sentinel_plan.md` and `docs/phase2_temporal_context.md`.

## What's wrong / Why
Phase 2 needs an isolated buffer module before touching listen/.

## One-sentence diff
Add RAM temporal context buffer with expire and clear.

## Plan (010)
**Root cause / approach:** New package `context/` with `TemporalFragment` (wall-clock `ts`, text, engine, segment_id) and thread-safe `TemporalBuffer` (append, expire, clear, list). Config `[context]`: enabled=false, retention_seconds=1800, segment_gap_seconds=8, hard_gap_seconds=120, dedupe_seconds=1.5, max_fragments, max_chars. Segment_id increments when gap between finals ≥ segment_gap_seconds. Enforce max_fragments/max_chars on append. No listen/manager wiring yet.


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
- [ ] `max_fragments` and `max_chars` hard caps drop oldest first (with expire)
- [ ] Buffer API is thread-safe for append vs clear
- [ ] Default `enabled=false` in config; `hard_gap_seconds` present (default 120)
- [ ] No listen/manager changes in this FEAT
- [ ] No disk writes; no fragment text at INFO
- [ ] Existing unittest suite still green

## Sentinel review (2026-12-11)
- Promoted alone with amended ACs (operator approve 2026-12-11).
- Do not promote 0002 until 0004 (privacy UI) is ordered before it.
- Out of scope for this FEAT: listen/, Ollaya, transcription capture.


## Testing instructions (020)
1. `.venv/bin/python -m unittest tests.test_context_buffer tests.test_core -q`
2. FAIL if buffer writes to disk or logs fragment text at INFO


## Status
| Phase | Status |
|-------|--------|
| Created | ready (promoted to agents/tasks) |
| Development | |
| Testing | |
| Closed | |
