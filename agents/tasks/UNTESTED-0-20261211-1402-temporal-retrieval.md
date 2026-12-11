# FEAT-0-20261211-0003-temporal-retrieval

## GitHub Issue
- **Number:** 0
- **Title:** Retrieve context by time window and recent segments
- **URL:**
- **Labels:** `phase2,context,2a,sentinel`
- **Created:** 2026-12-11
- **Note:** No GitHub issue #0 exists; label/`gh issue comment` skipped (Sentinel placeholder).

## Meta
- **Status:** `untested` (implementation complete)
- **Generated:** 2026-12-11T12:30Z
- **Priority:** P0
- **Assigned Agent:** `010-feature-coder` → `020-test` → `030` → `040`
- **Depends on:** FEAT-0-20261211-0001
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
2B needs a non-LLM retriever so we do not send the full buffer to the model.

## One-sentence diff
Retrieve context by time window and recent segments.

## Plan (010)
**Root cause / approach:** `context/retrieve.py` with `retrieve_near`, `retrieve_last_segments(k)`, and `retrieve_recent_cluster(hard_gap_seconds, max_segments, max_chars)` that walks backward until hard gap. `format_for_prompt` enforces max_chars. No LLM. Pure functions + fixed-clock tests.


**Files (likely):**
- `context/retrieve.py`
- `tests/test_context_retrieve.py`


**Skills / docs to skim:**
- `AGENTS.md`, `docs/phase2_sentinel_plan.md`, `docs/phase2_temporal_context.md`
- `docs/stability_audit.md` (do not break Always Listening)

**Out of scope:** Maestro 2C; embeddings; disk persistence; cloud LLM; changing wake matching rules; implementing later FEATs in this same PR.

## Acceptance Criteria
- [x] Given a synthetic timeline, retrieve_near returns only the neighborhood (e.g. 10:30–10:31 example)
- [x] `retrieve_recent_cluster` excludes older talk across `hard_gap_seconds`
- [x] `format_for_prompt` never emits more than `max_chars`
- [x] Empty buffer returns empty list without error
- [x] No embeddings dependency; no LLM calls


## Implementation notes (010 — 2026-12-11)
- Added `context/retrieve.py`: pure helpers `retrieve_near(start_ts, end_ts)`, `retrieve_last_segments(k)`, `retrieve_recent_cluster(hard_gap_seconds, max_segments, max_chars)`, `format_for_prompt(max_chars)`.
- Exported from `context/__init__.py`. No listen/, no LLM/HTTP/embedding deps (AST import check in tests).
- `docs/phase2_temporal_context.md` status updated: FEAT 0003 in-tree.
- GitHub issue #0 missing — could not add `agent:wip` / issue comment.

## Testing instructions (020)
1. `.venv/bin/python -m unittest tests.test_context_retrieve tests.test_context_buffer tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q`
2. Confirm `git diff` has **no** changes under `listen/`
3. Confirm `context/retrieve.py` imports are stdlib + `context.buffer` only (no ollama/openai/numpy/torch/http)

### 010 self-check (2026-12-11)
- Step 1: OK (`Ran 52 tests` including 15 retrieve)
- No listen/ edits
- Import AST check green


## Status
| Phase | Status |
|-------|--------|
| Created | ready (queued) |
| Development | done 2026-12-11 |
| Testing | |
| Closed | |
