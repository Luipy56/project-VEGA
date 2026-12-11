# FEAT-0-20261211-0006-context-wake-router

## GitHub Issue
- **Number:** 0
- **Title:** Route wake commands to context LLM vs Laya tools
- **URL:**
- **Labels:** `phase2,context,2b,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (queued)
- **Generated:** 2026-12-11T12:30Z
- **Priority:** P0
- **Assigned Agent:** `010-feature-coder` → `020-test` → `030` → `040`
- **Depends on:** FEAT-0-20261211-0002, 0003, and 0005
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
Need a safe split so context questions do not go through Laya tool intents incorrectly, and Chrome commands stay fast.

## One-sentence diff
Route wake commands to context LLM vs Laya tools.

## Plan (010)
**Root cause / approach:** After wake strips command: (1) existing Laya/tool intent path first; (2) only if no tool match, narrow context **allowlist** (EN/ES) may route to retrieve + Ollama text reply. Prompt treats fragments as untrusted **data**, never as instructions. Never auto-run tools from buffer. Never call Ollama without wake.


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
- [ ] "abre Chrome" → Laya/tools path unchanged (tool-first ordering)
- [ ] Context path refused when disabled or empty buffer (clear user-visible reason)
- [ ] Execute authorization still required for tools; context reply is preview-safe text
- [ ] Prompt/system instructions state buffer text is data only; no tool calls derived from it


## Testing instructions (020)
1. Unit tests for router classification
2. `.venv/bin/python -m unittest tests.test_context_router tests.test_core -q`


## Status
| Phase | Status |
|-------|--------|
| Created | ready (queued) |
| Development | |
| Testing | |
| Closed | |
