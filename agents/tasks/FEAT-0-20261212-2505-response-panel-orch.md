# FEAT-0-20261212-2505-response-panel-orch

## GitHub Issue
- **Number:** 0
- **Title:** Response Panel orchestration lifecycle + diagnostics
- **Labels:** `phase2,ui,response-panel,sentinel`
- **Created:** 2026-12-12

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P1
- **Depends on:** 2504
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`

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

## Acceptance Criteria
- [ ] Intermediate need_more_context never shown as final answer
- [ ] Diagnostics available in Details without logging private buffer text
- [ ] Tool path still idle on panel

## Testing instructions (020)
unit panel + manual typed orchestration smoke
