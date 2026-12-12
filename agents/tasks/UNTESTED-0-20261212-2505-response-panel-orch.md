# FEAT-0-20261212-2505-response-panel-orch

## GitHub Issue
- **Number:** 0
- **Title:** Response Panel orchestration lifecycle + diagnostics
- **Labels:** `phase2,ui,response-panel,sentinel`
- **Created:** 2026-12-12
- **Note:** Placeholder issue #0 (local sentinel queue). GitHub issue #0 does not resolve; labels/comments skipped. Product trail: Redmine `#8564`.

## Meta
- **Status:** `implemented` (awaiting 020)
- **Priority:** P1
- **Depends on:** 2504
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`
- **Version:** v0.0.47

## Research
UI states: Thinking / Retrieving additional context / Finalizing / Completed / Failed.
Only final answer visible. Diagnostics: route, model, iterations, chars/tokens, latency, final status.
Stale-request guards already exist — keep them.

## One-sentence diff
Map orchestration phases into the VEGA Response Panel without showing intermediate LLM drafts.

## Plan (010)
1. Extend response_panel + app.js/css for new phases.
2. Pass diagnostics via submit serialize details.
3. Tests for phase mapping + stale guard.

## Implementation notes (010)
- `response_panel.py`: phases `thinking` / `retrieving` / `finalizing` (+ legacy `generating` alias); `map_orch_phase`, `placeholder_for_phase`, `build_orch_diagnostics`, `estimate_tokens`.
- `main.py`: `CommandOutcome` orch_* fields; `set_orch_progress` / `get_orch_progress`; `_general_outcome` wires `on_phase` (clears after loop). Never copies `prompt_context` into outcome/Details.
- `ui.py`: `get_response_progress()` poll API; `_serialize_outcome` merges orch diagnostics; bans buffer/prompt keys from Details JSON.
- `ui_assets/app.js` + `styles.css`: phase labels/placeholders; progress poll while `submit` in flight; in-progress body never shows drafts; cancel stops poll.
- Tool path still `idle` on panel. Docs + CHANGELOG + MEMORY; version 0.0.47.

## Acceptance Criteria
- [x] Intermediate need_more_context never shown as final answer
- [x] Diagnostics available in Details without logging private buffer text
- [x] Tool path still idle on panel

## Testing instructions (020)

Coder preflight (2026-12-12):

```bash
.venv/bin/python -m unittest tests.test_response_panel tests.test_orchestrate \
  tests.test_intent_route tests.test_context_router tests.test_context_e2e \
  tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order \
  tests.test_wake_typed_run -q
# → OK (98 tests)

./scripts/smoke_ui_launch.sh
# → SMOKE OK
```

Tester checklist:

1. unittest `tests.test_response_panel` — phase mapping (thinking/retrieving/finalizing); placeholders have no draft/JSON; stale-guard rejects older generation; serialize Details has `orch_*` fields and no `prompt_context`/buffer dump; tool path `response_phase=idle`; `get_response_progress` maps retrieving → placeholder
2. Confirm orchestrate still never puts intermediate `need_more_context` into `CommandOutcome.result_text` (regression: `tests.test_orchestrate`)
3. Smoke UI launch
4. Manual typed orchestration smoke (Ollama up, Temporal Context on):
   - Buffer a few lines, then `VEGA what was I saying?`
   - Panel badge should move Thinking → (optional Retrieving/Finalizing) → Completed
   - Body shows only the final answer (not intermediate drafts)
   - Details JSON: `orch_iterations`, `orch_final_status`, `orch_context_chars`, `orch_estimated_tokens`, `orch_latency_ms`, `orch_phases` — no transcript dump
   - `VEGA volume up` leaves Response Panel idle (Last action shows tool)
