# FEAT-0-20261211-0007-what-was-i-saying-e2e

## GitHub Issue
- **Number:** 0
- **Title:** E2E: buffered speech + wake reminder via local LLM
- **URL:**
- **Labels:** `phase2,context,2b,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (queued)
- **Generated:** 2026-12-11T12:30Z
- **Priority:** P1
- **Assigned Agent:** `010-feature-coder` → `020-test` → `030` → `040`
- **Depends on:** FEAT-0-20261211-0004 and 0006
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
Close the Phase 2A/2B loop with the product example scenario.

## One-sentence diff
E2E: buffered speech + wake reminder via local LLM.

## Plan (010)
**Root cause / approach:** Integration test (synthetic buffer timeline + mocked or live Ollama) plus manual script. UI shows short reminder in result panel (TTS out of scope). Document FAIL if full buffer dumped into prompt without retrieval windowing.


**Files (likely):**
- `tests/test_context_e2e.py` (synthetic)
- `docs/phase2_validation.md` short manual checklist
- Minor UI glue if result text not already shown


**Skills / docs to skim:**
- `AGENTS.md`, `docs/phase2_sentinel_plan.md`, `docs/phase2_temporal_context.md`
- `docs/stability_audit.md` (do not break Always Listening)

**Out of scope:** Maestro 2C; embeddings; disk persistence; cloud LLM; changing wake matching rules; implementing later FEATs in this same PR.

## Acceptance Criteria
- [ ] Synthetic timeline reproduces 10:30–10:31 reminder path with mocked LLM
- [ ] Prompt to LLM contains neighborhood / recent cluster text, not entire 30m dump when older noise exists
- [ ] Older talk beyond hard_gap is absent from the prompt in the 10:20 vs 10:30 scenario
- [ ] Manual checklist documented
- [ ] Phase 1 eval_heldout / smoke still green


## Testing instructions (020)
1. `.venv/bin/python -m unittest tests.test_context_e2e -q`
2. `./scripts/smoke_ui_launch.sh`
3. Optional live: enable context, speak, ask VEGA what you were saying


## Status
| Phase | Status |
|-------|--------|
| Created | ready (queued) |
| Development | |
| Testing | |
| Closed | |
