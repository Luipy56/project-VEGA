# FEAT-0-20261212-2506-orch-e2e-regression

## GitHub Issue
- **Number:** 0
- **Title:** Orchestration e2e, acceptance probes, and performance notes
- **Labels:** `phase2,testing,e2e,sentinel`
- **Created:** 2026-12-12

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P1
- **Depends on:** 2504, 2505
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`

## Research
Cover brief §9: tool regression, general LLM, contextual recall, short initial context, boundaries, expansion, max iterations, empty buffer, negation, measure latency/tokens (document, don't invent targets).

## One-sentence diff
Add automated acceptance tests and a short measured report for the orchestration stack.

## Plan (010)
1. Synthetic e2e tests (mocked Ollama) for all §9 behaviors that are offline-safe.
2. Optional homemac live script for latency / prompt tokens / first-pass complete rate.
3. Docs checklist `docs/phase2_orchestration_validation.md`.

## Acceptance Criteria
- [ ] Offline suite covers tool / llm / expansion cap / empty buffer / negation
- [ ] Report path for live metrics (no false claims without numbers)
- [ ] Full unittest green

## Testing instructions (020)
unittest discover; optional live script on homemac


## Amendment 2026-12-12 (structured context)

Also cover (with 2507):
- General question with no historical context packed
- Follow-up using previous VEGA answer
- Historical transcript with tool command / prompt injection (data only)
- Current request not duplicated into history
- Reuse of previously transmitted fragments across separate user asks (no already_sent exclusion)
- Mixed ES/EN
