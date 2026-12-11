# FEAT-0-20261211-2001-vema-protocol-doc

## GitHub Issue
- **Number:** 0
- **Title:** Add VEMA protocol draft doc + JSON schema stub
- **Labels:** `phase2c,vema,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P0
- **Assigned Agent:** `010-feature-coder` → `020-test` → `030` → `040`
- **Depends on:** none
- **Sentinel watch:** `sentinel-vega-phase2c-20261211`

## Queue (operator 2026-12-11)

- Phase 2C / VEMA stub wiring. Model + live transport TBD.
- Process one FEAT at a time in filename order (2101-2106).
- Do not start if an earlier FEAT-0-20261211-21xx still exists.

## What's wrong / Why
Phase 2C needs a written VEGA↔Maestro contract before transports harden. Model and transport remain TBD.

## One-sentence diff
Add VEMA protocol draft doc + JSON schema stub.

## Plan (010)
Land `docs/vema_protocol.md` (draft already researched) and `context/vema_schema.json` (or `schemas/vema_task_create.schema.json`) describing envelope + `task.create` payload. Update `docs/phase2_temporal_context.md` 2C section to point here. No runtime wiring yet.

**Out of scope:** real Maestro HTTP; choosing Ollama model; listen changes.

## Acceptance Criteria
- [ ] `docs/vema_protocol.md` present with envelope, kinds, sanitize rules, open decisions
- [ ] JSON Schema file validates a sample `task.create` fixture in unittest
- [ ] phase2 doc links to VEMA draft
- [ ] No listen/ / Ollaya changes

## Testing instructions (020)
1. `.venv/bin/python -m unittest tests.test_vema_schema -q` (or equivalent)
2. Confirm docs linked from phase2_temporal_context.md
