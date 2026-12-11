# FEAT-0-20261211-2002-maestro-client-stub

## GitHub Issue
- **Number:** 0
- **Title:** Add MaestroClient protocol + StubMaestroClient
- **Labels:** `phase2c,vema,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P0
- **Depends on:** FEAT-0-20261211-2001
- **Sentinel watch:** `sentinel-vega-phase2c-20261211`

## Queue (operator 2026-12-11)

- Phase 2C / VEMA stub wiring. Model + live transport TBD.
- Process one FEAT at a time in filename order (2101-2106).
- Do not start if an earlier FEAT-0-20261211-21xx still exists.

## What's wrong / Why
Need a stable Python interface so AutoAgents can wire handoff without waiting for live Maestro transport.

## One-sentence diff
Add MaestroClient protocol + StubMaestroClient.

## Plan (010)
Add `context/maestro_client.py` with Protocol/`MaestroClient`: `create_task`, `get_status`, `ping`. Implement `StubMaestroClient` that validates payload against schema (from 2001), assigns local ids, stores in RAM dict, logs at INFO without dumping secrets. Config `[vema] enabled=false`, `transport=stub`.

**Out of scope:** network I/O to lu-zero; Discord posts; choosing LLM model.

## Acceptance Criteria
- [ ] Stub create_task returns id; get_status works
- [ ] Invalid payload rejected
- [ ] Unit tests with stub only
- [ ] Default transport stub; no network calls

## Testing instructions (020)
1. `.venv/bin/python -m unittest tests.test_maestro_client -q`
