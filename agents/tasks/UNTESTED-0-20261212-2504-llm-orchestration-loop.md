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
