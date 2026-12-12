# FEAT-0-20261212-2502-hybrid-context-retrieve

## GitHub Issue
- **Number:** 0
- **Title:** Hybrid initial context retrieval (min fragments + char budgets)
- **Labels:** `phase2,context,retrieval,sentinel`
- **Created:** 2026-12-12
- **Note:** Placeholder issue #0 (local sentinel queue). Progress comment posted on related closed #1.

## Meta
- **Status:** `implemented` (awaiting 020)
- **Priority:** P0
- **Depends on:** 2501 (or parallel if API-only; prefer after 2501 lands)
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`
- **Version:** v0.0.44

## Research
Defaults: MIN_FRAGMENTS=5, TARGET_CONTEXT_CHARS=3200, MAX_INITIAL_CONTEXT_CHARS=5600, ~4 chars/token.
Respect hard_gap, retention, enabled flag. No padding. Prefer recent cluster then expand older within boundary.

## One-sentence diff
Add hybrid retrieve that grows toward ~3200 chars (cap 5600) with min 5 fragments without crossing hard gaps.

## Plan (010)
1. Implement `retrieve_hybrid_initial` (or extend retrieve.py) with config knobs in `[context]`.
2. Unit tests: short 5 frags → expand; only 1800 available → send 1800; hard_gap stops mix; never exceed max.
3. Wire answer/orchestration callers to use hybrid for initial pack (2504 will consume).

## Implementation notes (010)
- `context/retrieve.py`: `retrieve_hybrid_initial` — walk newest→older within `hard_gap`; expand while `len < min_fragments` or `sum(len(text)) < target_chars`; stop before exceeding `max_chars`; no padding.
- Defaults exported: `DEFAULT_MIN_FRAGMENTS=5`, `DEFAULT_TARGET_CONTEXT_CHARS=3200`, `DEFAULT_MAX_INITIAL_CONTEXT_CHARS=5600`, `DEFAULT_ESTIMATED_CHARS_PER_TOKEN=4`.
- `ContextConfig` + `config.toml` `[context]`: `min_fragments`, `target_context_chars`, `max_initial_context_chars`, `estimated_chars_per_token`.
- `answer_context_query` now uses hybrid (pack cap = min(max_prompt_chars, config.max_initial)); VEMA path still uses `retrieve_recent_cluster`.
- Docs: `phase2_llm_orchestration.md`, `phase2_temporal_context.md`; CHANGELOG + MEMORY; version 0.0.44.

## Acceptance Criteria
- [x] Algorithm matches brief examples (1400→expand; 1800 alone OK; 3250 OK under max)
- [x] Hard gap / disabled / empty respected
- [x] Size accounting via len(text); no full tokenizer required
- [x] Offline tests green

## Testing instructions (020)

Coder preflight (2026-12-12):

```bash
.venv/bin/python -m unittest tests.test_context_retrieve tests.test_context_buffer \
  tests.test_context_router tests.test_context_e2e tests.test_core \
  tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q
# → OK (76 tests)

./scripts/smoke_ui_launch.sh
# → SMOKE OK
```

Tester checklist:

1. unittest `tests.test_context_retrieve` (hybrid class: 1400→expand, 1800 alone, 3250 under max, hard_gap, max cap) + buffer config defaults + router/e2e regression
2. Confirm empty / disabled buffer still refuse via `answer_context_query` (existing router tests)
3. Optional: inspect `config.toml` `[context]` hybrid knobs match defaults (5 / 3200 / 5600 / 4)
4. Smoke UI launch
)
