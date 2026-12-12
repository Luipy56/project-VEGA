# FEAT-0-20261212-2503-llm-structured-contract

## GitHub Issue
- **Number:** 0
- **Title:** Structured Qwen JSON response contract (Ollama schema)
- **Labels:** `phase2,llm,ollama,schema,sentinel`
- **Created:** 2026-12-12
- **Note:** Placeholder issue #0 (local sentinel queue). Progress comment posted on related closed #1.

## Meta
- **Status:** `implemented` (awaiting 020)
- **Priority:** P0
- **Depends on:** 2501
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`
- **Version:** v0.0.45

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

## Implementation notes (010)
- `context/llm_response_schema.json` (Draft 2020-12): statuses + conditional answer rules (`complete`/`insufficient_context` → non-empty string; `need_more_context` → null).
- `context/llm_response.py`: `LlmResponse` / `parse_llm_response` / `validate_llm_response_obj` via `jsonschema` (dataclasses; no pydantic).
- `OllamaClient.chat` / `generate`: `format` accepts `str | dict`; `chat_structured` defaults format to schema, `think=false`, local re-validate — garbage/timeout → `ok=False`.
- Docs: `phase2_llm_orchestration.md`, `phase2_ollama.md`; CHANGELOG + MEMORY; version 0.0.45.
- No orchestration loop yet (2504); no tool/filesystem side effects in client.

## Acceptance Criteria
- [x] Schema documented and tested
- [x] Invalid JSON never treated as successful user answer
- [x] No tool/filesystem side effects in client
- [x] Offline tests green

## Testing instructions (020)

Coder preflight (2026-12-12):

```bash
.venv/bin/python -m unittest tests.test_llm_response tests.test_ollama_client \
  tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order \
  tests.test_context_router tests.test_context_e2e -q
# → OK

./scripts/smoke_ui_launch.sh
# → SMOKE OK
```

Tester checklist:

1. unittest `tests.test_llm_response` — three statuses valid; empty/whitespace `complete` rejected; `need_more_context` with string rejected; garbage JSON / empty text rejected; `chat_structured` mocked payloads (schema in body, think=false, garbage → not ok)
2. Confirm `context/llm_response_schema.json` exists and matches contract in `docs/phase2_llm_orchestration.md`
3. Confirm invalid JSON path never sets a successful panel answer (parse `ok=False`)
4. Smoke UI launch
