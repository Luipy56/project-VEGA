# FEAT-0-20261211-0006-context-wake-router

## GitHub Issue
- **Number:** 0
- **Title:** Route wake commands to context LLM vs Laya tools
- **URL:**
- **Labels:** `phase2,context,2b,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (hold — awaiting promote)
- **Generated:** 2026-12-11T12:30Z
- **Priority:** P0
- **Assigned Agent:** `010-feature-coder` → `020-test` → `030` → `040`
- **Depends on:** FEAT-0-20261211-0003 and 0005
- **Source:** Human Sentinel brief (2026-12-11) — Phase 2 Temporal Context
- **Version at dump:** `0.0.18`
- **Sentinel watch:** `sentinel-vega-phase2-20261211`

## Research
- See `docs/phase2_sentinel_plan.md` and `docs/phase2_temporal_context.md`.

## What's wrong / Why
Need a safe split so context questions do not go through Laya tool intents incorrectly, and Chrome commands stay fast.

## One-sentence diff
Route wake commands to context LLM vs Laya tools.

## Plan (010)
**Root cause / approach:** After wake strips command, `context/router.py` detects context queries (EN/ES heuristics + optional small intent list). If match and context.enabled and buffer non-empty → retrieve + ollama → return text result (no tools). Else existing `CommandService` / Laya path. Never auto-run tools from buffer without wake+auth.


**Files (likely):**
- `context/router.py`
- `main.py` Always Listening / process_text integration
- `tests/test_context_router.py`


**Skills / docs to skim:**
- `AGENTS.md`, `docs/phase2_sentinel_plan.md`, `docs/phase2_temporal_context.md`
- `docs/stability_audit.md` (do not break Always Listening)

**Out of scope:** Maestro 2C; embeddings; disk persistence; cloud LLM; changing wake matching rules; implementing later FEATs in this same PR.

## Acceptance Criteria
- [ ] "what was I saying" / "qué estaba diciendo" → context path (mocked LLM)
- [ ] "abre Chrome" → Laya/tools path unchanged
- [ ] Context path refused when disabled or empty buffer (clear user-visible reason)
- [ ] Execute authorization still required for tools; context reply is preview-safe text


## Testing instructions (020)
1. Unit tests for router classification
2. `.venv/bin/python -m unittest tests.test_context_router tests.test_core -q`


## Status
| Phase | Status |
|-------|--------|
| Created | ready (hold) |
| Development | |
| Testing | |
| Closed | |
