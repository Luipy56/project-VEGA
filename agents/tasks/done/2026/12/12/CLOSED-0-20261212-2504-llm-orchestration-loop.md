---
## Closing summary (TOP)

- **What happened:** FEAT 2504 delivered a bounded ≤3-call LLM orchestration loop for general/context answers with expand/finalize/fallback.
- **What was done:** Added `context/orchestrate.py` wired into `_general_outcome`/`_context_outcome`, with `retrieve_expand`, hard cap of 3, FINAL iteration instruction, privacy for empty/disabled buffer, and docs/version notes.
- **What was tested:** 120 unit tests OK (including 23 orchestrate cases) and `smoke_ui_launch` SMOKE OK; optional live buffered-speech path skipped.
- **Why closed:** All acceptance criteria and tester checklist items passed (optional live path explicitly skipped).
- **Closed at (UTC):** 2026-12-12 00:16
---

# FEAT-0-20261212-2504-llm-orchestration-loop

## GitHub Issue
- **Number:** 0
- **Title:** Bounded VEGA LLM orchestration loop (max 3 inferences)
- **Labels:** `phase2,llm,orchestration,sentinel`
- **Created:** 2026-12-12
- **Note:** Placeholder issue #0 (local sentinel queue). Progress comment posted on related closed #1.

## Meta
- **Status:** `implemented` (awaiting 020)
- **Priority:** P0
- **Depends on:** 2502, 2503
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`
- **Version:** v0.0.46

## Research
VEGA prepares context, calls Qwen, on need_more_context expands, hard cap 3.
Iteration 3 injects trusted FINAL ITERATION instruction.
UI must not see intermediate need_more_context text.
Empty/disabled buffer → insufficient / safe message, no invented history.

## One-sentence diff
Replace single-shot general/context answers with a ≤3-call orchestration engine.

## Plan (010)
1. Add `context/orchestrate.py` (or similar) consuming hybrid retrieve + schema.
2. Replace `_general_outcome` / `_context_outcome` LLM bodies with orchestrator for `llm` route.
3. Enforce MAX_LLM_ITERATIONS=3 in code (not model honor system).
4. Unit tests with mocked client counting calls.

## Implementation notes (010)
- `context/orchestrate.py`: `orchestrate_llm_query` — hybrid initial pack → `chat_structured` → expand on `need_more_context` → hard cap 3; iter 3 injects trusted `FINAL_ITERATION_INSTRUCTION`; still-need_more / garbage → `SAFE_FALLBACK_ANSWER` (no 4th call).
- `context/retrieve.py`: `retrieve_expand` grows pack toward `max_chars` within hard_gap after hybrid stops near target.
- `main.py`: `_general_outcome` → orchestrator; `_context_outcome` delegates to same engine when allowlisted.
- Disabled/empty buffer: no transcript in prompt (no invented history); general knowledge still allowed.
- Never calls `tools.dispatch` / Chrome from orchestration.
- Docs: `phase2_llm_orchestration.md`, `phase2_ollama.md`, `phase2_temporal_context.md`, `laya_intent_router.md`; CHANGELOG + MEMORY; version 0.0.46.
- Panel phase UI (Thinking / Retrieving / Finalizing) remains FEAT 2505 (`on_phase` hook ready).

## Acceptance Criteria
- [x] Max 3 Ollama calls per user request (asserted)
- [x] complete stops early; need_more_context expands; iter3 finalizes or fallback
- [x] No Chrome/tool dispatch from orchestration
- [x] Privacy: disabled/empty buffer honored

## Testing instructions (020)

Coder preflight (2026-12-12):

```bash
.venv/bin/python -m unittest tests.test_orchestrate tests.test_intent_route \
  tests.test_context_router tests.test_context_e2e tests.test_context_retrieve \
  tests.test_llm_response tests.test_core tests.test_laya_guards tests.test_wake \
  tests.test_ui_launch_order -q
# → OK

./scripts/smoke_ui_launch.sh
# → SMOKE OK
```

Tester checklist:

1. unittest `tests.test_orchestrate` — complete stops at 1 call; forced `need_more_context` ×3 → exactly 3 calls + FINAL instruction + safe fallback; expand then complete = 2 calls; disabled/empty buffer has no invented transcript; `max_iterations=99` still caps at 3; CommandService llm uses `chat_structured` not free `chat`; no `dispatch`
2. unittest wake regressions: `test_intent_route`, `test_context_router`, `test_context_e2e` (reminder path includes hard-gap windowed transcript, excludes pre-gap noise)
3. Confirm intermediate `need_more_context` never becomes `CommandOutcome.result_text` success content (only final answer / fallback)
4. Smoke UI launch
5. Optional live: Temporal Context on + buffered speech → “VEGA, what was I saying?” (Ollama up) — Response Panel shows one final answer

## Test report

1. **Date/time (UTC):** start 2026-12-12 00:16:14 UTC; end 2026-12-12 00:16:31 UTC. Log window: `logs/vega.log` smoke `app.started` at 01:16:19 local (+01:00).
2. **Environment:** local macOS VEGA Pre-PoC; branch `main` @ `09202f8`; app version `0.0.48`; venv `.venv`; Ollaya `http://127.0.0.1:11435` (`laya:multilingual` up, HTTP 200); no Docker / no `BASE_URL`.
3. **What was tested:** FEAT 2504 bounded LLM orchestration (≤3 calls, expand/finalize/fallback, no tool dispatch, privacy empty/disabled); wake/context regressions; smoke UI launch. Optional live buffered-speech path not run (optional).
4. **Results:**
   - unittest `tests.test_orchestrate` (checklist 1) — **PASS** — 23/23 OK including `test_complete_stops_after_one_call`, `test_max_three_calls_when_always_need_more` (FINAL + `SAFE_FALLBACK_ANSWER`), `test_need_more_then_complete_is_two_calls`, disabled/empty transcript guards, `test_hard_cap_cannot_exceed_three_even_if_arg_higher`, `CommandService` `chat_structured` + `dispatch` not called
   - wake/context regressions (`test_intent_route`, `test_context_router`, `test_context_e2e`, plus retrieve/llm_response/core/guards/wake/ui) — **PASS** — combined suite **Ran 120 tests in 0.033s** → OK
   - intermediate `need_more_context` never surfaces as success `result_text` — **PASS** — forced need-more×3 yields `got.text == SAFE_FALLBACK_ANSWER`; llm route outcome uses final answer only (`test_llm_route_uses_chat_structured_not_free_chat`)
   - `./scripts/smoke_ui_launch.sh` — **PASS** — `SMOKE OK: UI launched without Cocoa abort (exit=0)`
   - optional live “what was I saying?” — **SKIP** — optional; offline orchestration coverage sufficient
5. **Overall:** **PASS**
6. **Product owner feedback:** Orchestration hard-caps at 3 Ollama structured calls, expands then completes in two, and falls back safely when still needing context—without inventing transcript or calling tools. Ready for 2505 panel phase UI and remaining UNTESTED siblings.
7. **URLs tested:** N/A — no browser
8. **Relevant log excerpts:**
```text
# unittest
Ran 120 tests in 0.033s
OK

# smoke
SMOKE OK: UI launched without Cocoa abort (exit=0)

# logs/vega.log (smoke window)
{"ts": "2026-12-12T01:16:19.834+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 825, "version": "0.0.48"}
```

**GitHub:** Issue #0 is a local sentinel placeholder — no GH comment/labels updated.
