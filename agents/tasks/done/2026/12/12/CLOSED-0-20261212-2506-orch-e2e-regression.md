---
## Closing summary (TOP)

- **What happened:** Orchestration e2e regression (FEAT 2506) completed implementation and passed tester verification on main.
- **What was done:** Added 16 mocked-Ollama acceptance probes, validation checklist docs, and optional live metrics script; docs pointers updated across Phase 2 orchestration docs.
- **What was tested:** Offline orch/orchestrate/context/core suites and UI smoke all PASS; live metrics measured on homemac (first_pass_complete_rate=0.571, no invented numbers).
- **Why closed:** All acceptance criteria and tester FAIL-criteria checks passed.
- **Closed at (UTC):** 2026-12-12 00:25
---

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

## Test report

1. **Date/time (UTC):** 2026-12-12 00:24:06 start → 00:24:20 finish. Log window skimmed `logs/vega.log` ~2026-12-11T23:56 → 2026-12-12T01:24 local (+01).
2. **Environment:** local Mac app (no compose/BASE_URL). Branch `main` @ `338d274`. Python `.venv`. Version artifact `0.0.48` (smoke `app.started`). Ollama live optional: `qwen3.5:9b` @ `http://127.0.0.1:11434`.
3. **What was tested:** Offline orch e2e probes (§9 + 2507 amendment), orchestrate/context e2e, core/guards/wake/ui unit suite, UI smoke; optional live metrics script (measured, not SLO-gated).
4. **Results:**
   - `tests.test_orch_e2e` (16 mocked probes) — **PASS** — `Ran 16 tests in 0.003s` OK
   - `tests.test_orchestrate` + `tests.test_context_e2e` (28) — **PASS** — OK
   - `tests.test_core` + `test_laya_guards` + `test_wake` + `test_ui_launch_order` (25) — **PASS** — OK
   - `./scripts/smoke_ui_launch.sh` — **PASS** — `SMOKE OK: UI launched without Cocoa abort (exit=0)`
   - Optional `scripts/orch_live_metrics.py` — **PASS (measured)** — exit 0; first_pass_complete_rate=0.571; wall ms ~830–2322 across 7 fixtures; prompt_eval_count present; no invented numbers
   - FAIL criteria check (retention dump / orch tool dispatch / fake metrics) — **PASS** — offline suite green; live script ran for real
5. **Overall:** **PASS**
6. **Product owner feedback:** Orchestration acceptance suite is solid offline and matches the validation table; smoke still clean at v0.0.48. Live metrics are useful as a homemac baseline only—do not turn the 0.571 first-pass rate or per-fixture latencies into SLOs without a deliberate follow-up.
7. **URLs tested:** N/A — no browser
8. **Relevant log excerpts:**
   - unittest: `Ran 16 tests… OK` / `Ran 28 tests… OK` / `Ran 25 tests… OK`
   - smoke: `SMOKE OK: UI launched without Cocoa abort (exit=0)`
   - `logs/vega.log`: `{"event":"app.started","version":"0.0.48",…}` at `2026-12-12T01:24:15.927+01:00` (pid 13647)
   - live metrics (excerpt): `"first_pass_complete_rate": 0.571`, fixtures `general_en`/`general_es`/`recall_es`/`prior_general` complete in 1 iter; `recall_en`/`empty_recall` used 3 iters; notes say measured only / `DEFAULT_ESTIMATED_CHARS_PER_TOKEN = 4`
