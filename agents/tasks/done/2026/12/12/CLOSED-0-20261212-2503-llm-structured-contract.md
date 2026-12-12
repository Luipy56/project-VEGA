---
## Closing summary (TOP)

- **What happened:** Structured Qwen JSON response contract (schema + local validation) was implemented and tester-verified for the LLM orch sentinel queue.
- **What was done:** Added `llm_response_schema.json` / `parse_llm_response` and `chat_structured` (format schema, `think=false`, reject garbage); docs and version bumped; no orchestration or side effects.
- **What was tested:** 76 unit tests OK (schema statuses, garbage/`ok=False`, mocked `chat_structured`); smoke UI launch SMOKE OK.
- **Why closed:** All acceptance criteria and tester checklist passed.
- **Closed at (UTC):** 2026-12-12 00:15
---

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

## Test report

1. **Date/time (UTC):** start 2026-12-12 00:14:15 UTC; end 2026-12-12 00:14:35 UTC. Log window: `logs/vega.log` around smoke (`app.started` 01:14:23 local / 00:14 UTC).
2. **Environment:** local macOS VEGA Pre-PoC; branch `main` @ `7ccb28a`; venv `.venv`; no Docker / no `BASE_URL` (local app). Ollaya not required for offline unit/smoke path.
3. **What was tested:** structured LLM response schema + `parse_llm_response` / `chat_structured` contract; docs alignment; required unit suite; smoke UI launch (per Testing instructions).
4. **Results:**
   - unittest `tests.test_llm_response` (+ `test_ollama_client`, core/guards/wake/ui/context suites) — **PASS** — `Ran 76 tests in 0.030s` → OK
   - three statuses valid; empty/whitespace `complete` rejected; `need_more_context` + string rejected; garbage/empty rejected — **PASS** — direct `parse_llm_response` contract checks all PASS; suite includes matching cases
   - `chat_structured` mocked: schema in body, `think=false`, garbage → not ok — **PASS** — `StructuredChatMockTests` OK (`think is False`, format object, garbage/timeout `ok=False`)
   - `context/llm_response_schema.json` exists and matches `docs/phase2_llm_orchestration.md` — **PASS** — enum `complete|need_more_context|insufficient_context`; doc cites schema file + rules
   - invalid JSON never treated as successful answer (`ok=False`) — **PASS** — garbage/empty parse + `chat_structured_rejects_garbage` / transport failure
   - `./scripts/smoke_ui_launch.sh` — **PASS** — `SMOKE OK: UI launched without Cocoa abort (exit=0)`
5. **Overall:** **PASS**
6. **Product owner feedback:** Schema + local validation look solid for the sentinel queue: bad model text cannot surface as a successful answer, and `chat_structured` forces `think=false` with the JSON Schema format. Ready for 2504 orchestration to consume this contract without relaxing guards.
7. **URLs tested:** N/A — no browser
8. **Relevant log excerpts:**
```text
# unittest
Ran 76 tests in 0.030s
OK

# smoke
SMOKE OK: UI launched without Cocoa abort (exit=0)

# logs/vega.log (smoke window)
{"ts": "2026-12-12T01:14:23.621+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 96900, "version": "0.0.48"}
```

**GitHub:** Issue #0 is a local sentinel placeholder — no GH comment/labels updated.
