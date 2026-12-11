# FEAT-0-20261211-2004-vema-wake-router

## GitHub Issue
- **Number:** 0
- **Title:** Route Maestro-delegation wakes through VEMA stub
- **Labels:** `phase2c,vema,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P0
- **Depends on:** FEAT-0-20261211-2002 and 2003
- **Sentinel watch:** `sentinel-vega-phase2c-20261211`

## What's wrong / Why
Wake path can already do context reminders; need a branch for “dile a Maestro / ask Maestro / delega…” without stealing Laya tools.

## One-sentence diff
Route Maestro-delegation wakes through VEMA stub.

## Plan (010)
Extend `context/router.py` (tool-first still): after Laya miss, detect VEMA allowlist (EN/ES). If `[vema] enabled`, sanitize → `MaestroClient.create_task` → return short UI text with task id (stub). Respect dry_run. No auto tool execution from buffer.

**Out of scope:** live Maestro endpoint; TTS.

## Acceptance Criteria
- [ ] “abre Chrome” still Laya/tools
- [ ] “dile a Maestro que revise Redmine” → VEMA path (mocked)
- [ ] Disabled vema → clear refusal
- [ ] Tests for classification + stub handoff

## Testing instructions (020)
1. `.venv/bin/python -m unittest tests.test_vema_router tests.test_context_router -q`
