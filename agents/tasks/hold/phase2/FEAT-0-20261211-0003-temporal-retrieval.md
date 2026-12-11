# FEAT-0-20261211-0003-temporal-retrieval

## GitHub Issue
- **Number:** 0
- **Title:** Retrieve context by time window and recent segments
- **URL:**
- **Labels:** `phase2,context,2a,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (hold — awaiting promote)
- **Generated:** 2026-12-11T12:30Z
- **Priority:** P0
- **Assigned Agent:** `010-feature-coder` → `020-test` → `030` → `040`
- **Depends on:** FEAT-0-20261211-0001
- **Source:** Human Sentinel brief (2026-12-11) — Phase 2 Temporal Context
- **Version at dump:** `0.0.18`
- **Sentinel watch:** `sentinel-vega-phase2-20261211`

## Research
- See `docs/phase2_sentinel_plan.md` and `docs/phase2_temporal_context.md`.

## What's wrong / Why
2B needs a non-LLM retriever so we do not send the full buffer to the model.

## One-sentence diff
Retrieve context by time window and recent segments.

## Plan (010)
**Root cause / approach:** `context/retrieve.py` with `retrieve_near(now, before_s, after_s)`, `retrieve_last_segments(k)`, `format_for_prompt(fragments)`. Pure functions + tests with fixed clocks.


**Files (likely):**
- `context/retrieve.py`
- `tests/test_context_retrieve.py`


**Skills / docs to skim:**
- `AGENTS.md`, `docs/phase2_sentinel_plan.md`, `docs/phase2_temporal_context.md`
- `docs/stability_audit.md` (do not break Always Listening)

**Out of scope:** Maestro 2C; embeddings; disk persistence; cloud LLM; changing wake matching rules; implementing later FEATs in this same PR.

## Acceptance Criteria
- [ ] Given a synthetic timeline, retrieve_near returns only the neighborhood (e.g. 10:30–10:31 example)
- [ ] Empty buffer returns empty list without error
- [ ] No embeddings dependency


## Testing instructions (020)
1. `.venv/bin/python -m unittest tests.test_context_retrieve -q`


## Status
| Phase | Status |
|-------|--------|
| Created | ready (hold) |
| Development | |
| Testing | |
| Closed | |
