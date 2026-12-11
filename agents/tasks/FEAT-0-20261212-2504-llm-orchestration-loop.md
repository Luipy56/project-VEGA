# FEAT-0-20261212-2504-llm-orchestration-loop

## GitHub Issue
- **Number:** 0
- **Title:** Bounded VEGA LLM orchestration loop (max 3 inferences)
- **Labels:** `phase2,llm,orchestration,sentinel`
- **Created:** 2026-12-12

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P0
- **Depends on:** 2502, 2503
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`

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

## Acceptance Criteria
- [ ] Max 3 Ollama calls per user request (asserted)
- [ ] complete stops early; need_more_context expands; iter3 finalizes or fallback
- [ ] No Chrome/tool dispatch from orchestration
- [ ] Privacy: disabled/empty buffer honored

## Testing instructions (020)
mocked expansion + forced need_more_context ×3; live smoke optional
