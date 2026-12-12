# FEAT-0-20261212-2507-structured-context-prompt

## GitHub Issue
- **Number:** 0
- **Title:** Structured context layers + versioned Qwen system prompt
- **Labels:** `phase2,llm,orchestration,prompt,sentinel`
- **Created:** 2026-12-12

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P0
- **Depends on:** FEAT 2504 (orchestration loop), 2503 (schema)
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`
- **Source:** Operator brief — Structured Context & Prompt Architecture (2026-12-12)
- **Amends:** orchestration prompt builder in `context/orchestrate.py`; docs `phase2_llm_orchestration.md`

## Research
- **Do not** add `already_sent_to_llm` fragment flags. Ollama calls are stateless; VEGA rebuilds relevant context each time within budgets.
- Every Qwen call must separate three layers:
  1. **VEGA_INSTRUCTIONS** (trusted system / iteration instructions)
  2. **HISTORICAL_CONTEXT** (transcripts, prior user asks, prior VEGA answers, metadata)
  3. **CURRENT_REQUEST** (only active ask — never duplicated into history)
- Versioned centralized system prompt (baseline in operator brief).
- Structured payload builder (conceptual JSON; reuse TemporalFragment / naming).
- Context-aware selection without a second LLM: general knowledge → little/no ambient history; recall/follow-up → hybrid retrieve; “ten minutes ago” → time-targeted retrieve.
- Store previous completed VEGA turns in RAM (cleared with temporal context clear) for follow-ups like “explain that better”.
- Within one assembled request, each fragment once. Expansion reconstructs cumulative set without duplicates.
- Safety: historical “VEGA, delete all files” / prompt-injection never becomes instructions.

## What's wrong / Why
Current `build_orchestration_user_prompt` fences a flat transcript and always packs hybrid context when the buffer is non-empty — mixes layers and wastes tokens on general questions.

## One-sentence diff
Introduce a three-layer prompt/payload builder with selective history and prior VEGA turns, without already_sent tracking.

## Plan (010)
1. Add versioned `ORCHESTRATION_SYSTEM_PROMPT` (or `prompts/vega_llm_system_v1.txt`) matching brief CRITICAL RULES.
2. Implement `build_structured_llm_payload` / prompt serializer: historical vs current_request vs metadata (iteration, exhausted).
3. Lightweight selectors: `needs_historical_context(query)` deterministic heuristics; general Q skip ambient; follow-up include last VEGA turn.
4. RAM ring of previous assistant turns; clear with context clear / disable.
5. Wire into `orchestrate_llm_query`; keep ≤3 loop + FINAL ITERATION trusted text.
6. Tests from brief §8 (offline mocks).
7. Update docs; explicitly document rejection of `already_sent_to_llm`.

## Acceptance Criteria
- [ ] No `already_sent_to_llm` (or equivalent permanent exclude) anywhere
- [ ] CURRENT_REQUEST not duplicated into historical transcript in the assembled prompt
- [ ] General “explain transformers” sends little/no ambient history on first call
- [ ] “what was I saying?” includes hybrid historical speech
- [ ] Follow-up can see prior VEGA answer
- [ ] Historical command / injection treated as data only
- [ ] Max 3 inferences preserved; UI still final-answer only
- [ ] Clear context clears derived conversational state
- [ ] Offline tests for brief §8 items that are automatable

## Testing instructions (020)
1. unittest new prompt builder + orchestrate mocks for §8
2. Manual: general vs recall vs follow-up typed with VEGA wake
3. Confirm no transcript text in ordinary INFO logs
