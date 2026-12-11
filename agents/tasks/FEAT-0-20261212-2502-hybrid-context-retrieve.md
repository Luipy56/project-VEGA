# FEAT-0-20261212-2502-hybrid-context-retrieve

## GitHub Issue
- **Number:** 0
- **Title:** Hybrid initial context retrieval (min fragments + char budgets)
- **Labels:** `phase2,context,retrieval,sentinel`
- **Created:** 2026-12-12

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P0
- **Depends on:** 2501 (or parallel if API-only; prefer after 2501 lands)
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`

## Research
Defaults: MIN_FRAGMENTS=5, TARGET_CONTEXT_CHARS=3200, MAX_INITIAL_CONTEXT_CHARS=5600, ~4 chars/token.
Respect hard_gap, retention, enabled flag. No padding. Prefer recent cluster then expand older within boundary.

## One-sentence diff
Add hybrid retrieve that grows toward ~3200 chars (cap 5600) with min 5 fragments without crossing hard gaps.

## Plan (010)
1. Implement `retrieve_hybrid_initial` (or extend retrieve.py) with config knobs in `[context]`.
2. Unit tests: short 5 frags → expand; only 1800 available → send 1800; hard_gap stops mix; never exceed max.
3. Wire answer/orchestration callers to use hybrid for initial pack (2504 will consume).

## Acceptance Criteria
- [ ] Algorithm matches brief examples (1400→expand; 1800 alone OK; 3250 OK under max)
- [ ] Hard gap / disabled / empty respected
- [ ] Size accounting via len(text); no full tokenizer required
- [ ] Offline tests green

## Testing instructions (020)
unittest retrieve + synthetic timelines from brief §9
