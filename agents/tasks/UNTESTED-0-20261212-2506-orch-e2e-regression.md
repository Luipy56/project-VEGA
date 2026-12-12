# FEAT-0-20261212-2506-orch-e2e-regression

## GitHub Issue
- **Number:** 0 (no linked GitHub issue — sentinel queue only)
- **Title:** Orchestration e2e, acceptance probes, and performance notes
- **Labels:** `phase2,testing,e2e,sentinel`
- **Created:** 2026-12-12

## Meta
- **Status:** `untested` (implementation complete; awaiting 020)
- **Priority:** P1
- **Depends on:** 2504, 2505 (2507 amendment probes included)
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`
- **Version:** `0.0.48`

## Research
Cover brief §9: tool regression, general LLM, contextual recall, short initial context, boundaries, expansion, max iterations, empty buffer, negation, measure latency/tokens (document, don't invent targets).

## One-sentence diff
Add automated acceptance tests and a short measured report for the orchestration stack.

## Plan (010)
1. Synthetic e2e tests (mocked Ollama) for all §9 behaviors that are offline-safe.
2. Optional homemac live script for latency / prompt tokens / first-pass complete rate.
3. Docs checklist `docs/phase2_orchestration_validation.md`.

## Acceptance Criteria
- [x] Offline suite covers tool / llm / expansion cap / empty buffer / negation
- [x] Report path for live metrics (no false claims without numbers)
- [x] Full unittest green

## Implementation notes (010)

- `tests/test_orch_e2e.py` — 16 mocked-Ollama acceptance probes (§9 + 2507 amendment).
- `docs/phase2_orchestration_validation.md` — automated/manual/live checklist.
- `scripts/orch_live_metrics.py` — optional homemac live latency/token/first-pass report (exits non-zero if Ollama down; never invents numbers).
- Docs pointers: `phase2_llm_orchestration.md`, `phase2_ollama.md`, `phase2_temporal_context.md`.
- GitHub issue `0`: skipped `gh issue comment` / `agent:wip` label (no issue).

## Amendment 2026-12-12 (structured context)

Also cover (with 2507):
- General question with no historical context packed
- Follow-up using previous VEGA answer
- Historical transcript with tool command / prompt injection (data only)
- Current request not duplicated into history
- Reuse of previously transmitted fragments across separate user asks (no already_sent exclusion)
- Mixed ES/EN

## Testing instructions (020)

```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_orch_e2e -q
.venv/bin/python -m unittest tests.test_orchestrate tests.test_context_e2e -q
.venv/bin/python -m unittest \
  tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q
./scripts/smoke_ui_launch.sh
```

Optional live (homemac, Ollama up — measure only, do not invent targets):

```bash
.venv/bin/python scripts/orch_live_metrics.py
# or: .venv/bin/python scripts/orch_live_metrics.py --out docs/_orch_live_raw.json
```

**PASS:** all offline probes green per `docs/phase2_orchestration_validation.md` table; smoke OK.
**FAIL:** retention dump in recall prompt, tool dispatch from orch, or invented live metrics without a script run.
