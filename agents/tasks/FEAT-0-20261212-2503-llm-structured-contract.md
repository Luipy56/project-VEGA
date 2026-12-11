# FEAT-0-20261212-2503-llm-structured-contract

## GitHub Issue
- **Number:** 0
- **Title:** Structured Qwen JSON response contract (Ollama schema)
- **Labels:** `phase2,llm,ollama,schema,sentinel`
- **Created:** 2026-12-12

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P0
- **Depends on:** 2501
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`

## Research
Statuses: complete | need_more_context | insufficient_context with `answer` string|null.
Use Ollama structured output / format json + local JSON Schema validation.
Malformed / timeout = app error.

## One-sentence diff
Define and validate a tiny Qwen response schema; parse into typed objects inside VEGA.

## Plan (010)
1. Add schema module + pydantic/dataclasses validator.
2. Extend ollama_client chat helper for format/schema + think=false.
3. Unit tests: valid three statuses; reject garbage; empty answer rules.

## Acceptance Criteria
- [ ] Schema documented and tested
- [ ] Invalid JSON never treated as successful user answer
- [ ] No tool/filesystem side effects in client

## Testing instructions (020)
unittest schema + mocked Ollama payloads
