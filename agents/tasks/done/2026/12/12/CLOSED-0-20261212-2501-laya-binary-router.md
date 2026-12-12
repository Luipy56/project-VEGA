---
## Closing summary (TOP)

- **What happened:** FEAT 2501 simplified Laya post-reject routing to binary `local_tool` vs `llm` (plus safe `unknown`), collapsing prior `llm_general`/`llm_context` splits.
- **What was done:** Updated `intent_route` + `main.py` reject handoff, eval JSONL labels (158 + 32 held-out), docs/CHANGELOG/MEMORY, and CommandService tests so conversational/context phrases share one `llm` route without lowering tool thresholds.
- **What was tested:** 85 related unit tests, route eval 158/158 and held-out 32/32, smoke UI, and live EN/ES process_text probes (open Chrome / explain / what was I saying / don't open Chrome) — overall **PASS**.
- **Why closed:** All acceptance criteria met; tester reported PASS with routes ⊆ {local_tool, llm, unknown} and negation non-executing.
- **Closed at (UTC):** 2026-12-12 00:00
---

# FEAT-0-20261212-2501-laya-binary-router

## GitHub Issue
- **Number:** 0
- **Title:** Simplify Laya to binary router (local_tool vs llm)
- **Labels:** `phase2,laya,routing,sentinel`
- **Created:** 2026-12-12
- **Note:** Placeholder issue #0 (local sentinel queue). Progress comment posted on related closed #1.

## Meta
- **Status:** `implemented` (awaiting 020)
- **Priority:** P0
- **Depends on:** FEAT 2401/2402 CLOSED
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`
- **Source:** Operator brief — Laya Routing Simplification (2026-12-12)
- **Amends:** FEAT 2401 top-level routes (collapse llm_general/llm_context into llm)
- **Version:** v0.0.43

## Research
- Laya must only decide: authorized local tool vs delegate to LLM.
- Do not ask Laya to classify general vs context vs chat vs Maestro.
- Keep detailed macOS intent catalogue + confidence thresholds (never silently lower).
- Hard rejects (negation of tools, unsafe) stay `unknown` / non-executing — may clarify via LLM later in orchestration FEAT, but never execute Chrome on "don't open Chrome".
- VEMA path untouched / out of scope.

## What's wrong / Why
Post-2401 heuristics over-split LLM paths; Laya owns too much conversational routing.

## One-sentence diff
Collapse post-reject routing to local_tool vs llm (plus safe unknown), leaving context to VEGA orchestration.

## Plan (010)
1. Change `context/intent_route.py` routes to `local_tool` | `llm` | `unknown`.
2. Wire `main.py` process_text: tool accept → tools; `llm` → hand off to orchestration stub (call existing general path temporarily until 2504) — do not branch on phrase allowlists for context vs general.
3. Preserve negation/unsupported tool non-execution tests.
4. Update eval dataset labels / `scripts/eval_laya_routes.py` / docs.
5. Unit + regression: open Chrome; don't open Chrome; explain transformers → llm.

## Implementation notes (010)
- `context/intent_route.py`: `ROUTE_LLM`; deprecated aliases `ROUTE_LLM_GENERAL` / `ROUTE_LLM_CONTEXT` → same string; `GENERAL_INTENT = "llm"`.
- `main.py` reject path: VEMA allowlist first, then `llm` → `_general_outcome`; removed context / allowlist fallback branches from wake wiring (`_context_outcome` kept for later orchestration).
- Eval JSONL labels `llm_general`/`llm_context` → `llm` (158 + 32 heldout).
- Docs: `docs/laya_intent_router.md`, `docs/phase2_llm_orchestration.md`, `docs/phase2_temporal_context.md`; CHANGELOG + MEMORY.
- CommandService e2e/router tests updated for binary stub; direct `answer_context_query` coverage retained.

## Acceptance Criteria
- [x] "VEGA, open Chrome" → local_tool, no Qwen
- [x] "VEGA, explain transformers" → llm (no Laya context subclass)
- [x] "VEGA, what was I saying?" → llm (not a separate Laya context route)
- [x] "VEGA, don't open Chrome" → no Chrome execution
- [x] Thresholds not silently lowered
- [x] Offline unit/eval green; VEMA code paths not required for this FEAT

## Testing instructions (020)

Coder preflight (2026-12-12):

```bash
.venv/bin/python -m unittest tests.test_intent_route tests.test_context_router \
  tests.test_context_e2e tests.test_wake_typed_run tests.test_core \
  tests.test_laya_guards tests.test_wake tests.test_ui_launch_order \
  tests.test_response_panel -q
# → OK (74 tests)

.venv/bin/python scripts/eval_laya_routes.py
# → n=158 correct=158 accuracy=1.000 (llm 74, local_tool 39, unknown 45)

.venv/bin/python scripts/eval_laya_routes.py --dataset tests/eval_laya_routes_heldout.jsonl
# → n=32 correct=32

./scripts/smoke_ui_launch.sh
# → SMOKE OK
```

Tester checklist:

1. unittest intent_route + context_router + context_e2e + wake_typed + core + laya_guards + wake + ui_launch_order + response_panel
2. `scripts/eval_laya_routes.py` (all + heldout) — expect only `local_tool` / `llm` / `unknown`
3. Manual typed (wake required):
   - open Chrome / abre Chrome → `route: local_tool`, no Qwen
   - explain transformers / explica qué es un transformer → `route: llm`, Response Panel
   - what was I saying? / qué estaba diciendo → `route: llm` (general stub until 2504; not `llm_context`)
   - don't open Chrome / no abras Chrome → Rejected, no dispatch
4. Confirm Details JSON `route` is never `llm_general` / `llm_context`
5. VEMA path (if enabled) still separate; no regression required for this FEAT offline

## Test report

1. **Date/time (UTC):** 2026-12-11 23:58:50 start → 2026-12-11 23:59:38 end. Log window skimmed `logs/vega.log` (smoke UI starts around 00:58 local / prior unit probes).
2. **Environment:** local macOS Pre-PoC; branch `main` @ `d43dd4b`; venv `.venv`; Ollaya `http://127.0.0.1:11435` (`laya:multilingual` up); no Docker/compose; `BASE_URL` N/A.
3. **What was tested:** FEAT 2501 binary router — unittest suite from Testing instructions; `eval_laya_routes` train+heldout; smoke UI; live `CommandService.process_text` checklist (wake-stripped, `execute_allowed=False`) for EN/ES open Chrome / explain / what was I saying / don't open Chrome; route labels never `llm_general`/`llm_context`.
4. **Results:**
   - Unittest (intent_route, context_router, context_e2e, wake_typed_run, core, laya_guards, wake, ui_launch_order, response_panel): **PASS** — `Ran 85 tests in 0.009s OK`
   - `scripts/eval_laya_routes.py`: **PASS** — n=158 correct=158 accuracy=1.000 (llm 74, local_tool 39, unknown 45)
   - heldout eval: **PASS** — n=32 correct=32 (llm 14, local_tool 8, unknown 10); labels ⊆ {local_tool, llm, unknown}
   - `./scripts/smoke_ui_launch.sh`: **PASS** — `SMOKE OK: UI launched without Cocoa abort (exit=0)`
   - open Chrome / abre Chrome → `route=local_tool`, Preview, not executed: **PASS**
   - explain transformers / explica qué es un transformer → `route=llm`, Completed LLM answer: **PASS**
   - what was I saying? / qué estaba diciendo → `route=llm` (reason context→llm, not llm_context): **PASS**
   - don't open Chrome / no abras Chrome → Rejected, `route=unknown`, executed=False: **PASS**
   - Details/outcome `route` never `llm_general`/`llm_context`: **PASS**
   - VEMA offline regression: **N/A** (explicitly not required)
5. **Overall:** **PASS**
6. **Product owner feedback:** Binary Laya routing behaves as specified: tools stay local, conversational/context phrases collapse to a single `llm` route, and negation stays non-executing. Offline eval is perfect and live Ollaya checks match the acceptance utterances in both EN and ES.
7. **URLs tested:** N/A — no browser
8. **Relevant log excerpts:**
   - Smoke: `SMOKE OK: UI launched without Cocoa abort (exit=0)`
   - `logs/vega.log`: `{"ts": "2026-12-12T00:58:53.575+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 78199, "version": "0.0.47"}`
   - Live process_text: `open Chrome` → `route='local_tool'`; `explain transformers` → `route='llm'`; `don't open Chrome` → `state=Rejected route='unknown' result='Lexical guard: negation'`
