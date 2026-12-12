---
## Closing summary (TOP)

- **What happened:** LLM-first router cleanup replaced multi-path intent routing with a single authoritative `route_request` path (internal → conservative Laya tools → Qwen default).
- **What was done:** Removed conversational allowlists and soft-miss dump paths; Manual Run optional wake; Always Listening wake gate kept; eval relabelled; docs/CHANGELOG at v0.0.62.
- **What was tested:** 55+31 unit tests PASS; route eval 158/158 and heldout 32/32; smoke UI OK; soft-miss/negation/Manual Run cases covered.
- **Why closed:** All acceptance criteria passed; tester overall PASS.
- **Closed at (UTC):** 2026-12-12 13:11
---

# FEAT-0-20261212-1302-router-llm-first-cleanup

## Meta
- **Status:** closed
- **Priority:** P0
- **Depends on:** none
- **Catalog project:** project-VEGA
- **Host:** homemac
- **Note:** Placeholder issue #0 (local sentinel queue). GitHub issue #0 does
  not resolve; labels/comments skipped. Product trail: Redmine `#8564`.

## What's wrong / Why
Routing accumulated hardcoded follow-up phrases, special cases, and legacy
`unknown`/dump paths. Laya was overloaded with conversation classification.
Goal: one authoritative route — internal control → Laya tools (conservative) →
Qwen (default). No conversational allowlists. Soft Laya misses → LLM.

## One-sentence diff
Replace multi-path intent routing with a single LLM-first fallback after
conservative local-tool detection; delete obsolete branches.

## Plan (coder)
1. Audit `context/intent_route.py`, `ui.py` CommandService routing, Always Listening
   dispatch, Extended Voice, and any wake dump/discard paths.
2. Implement conceptual `route_request`: internal → Laya tool (safe) → Qwen.
3. Remove follow-up phrase allowlists from orchestration routing decisions
   (keep temporal retrieve heuristics only if still needed for packing, not for
   whether LLM runs).
4. Ensure Laya `unknown`/low-confidence/malformed → Qwen or safe non-executing
   fallback; never tool execution.
5. Align Always Listening, Manual Run, Extended Mode on the same router.
6. Regression tests per brief §10 (tool + LLM fallback + lifecycle).
7. Do **not** add VEMA features in this FEAT.

## Acceptance Criteria
- [x] Soft Laya miss / unknown → Qwen (no silent dump)
- [x] Negation / unsupported / multi-action still block tools
- [x] No required special phrase to reach LLM
- [x] Manual Run works without wake word
- [x] Always Listening still requires wake word before routing
- [x] Unit tests green for routes / lifecycle (intent_route, orch_e2e, buffer sequence)
- [x] Docs/CHANGELOG note the architectural cleanup

## Implementation notes
- `context/intent_route.route_request` is the authoritative classifier;
  `classify_top_level_route` kept as alias.
- Phrase allowlists / strong-unknown gates removed from routing; empty →
  `unknown` only.
- `ui.submit` Manual Run: optional wake strip; Always Listening unchanged.
- Eval JSONL relabelled former `unknown` rows → `llm` (158/158, heldout 32/32).
- Docs: `docs/laya_intent_router.md`, `docs/phase2_orchestration_validation.md`,
  CHANGELOG 0.0.62.
- Landed on `main` as `ffea2b1` (v0.0.62); follow-up: `test_core` soft-miss → llm.

## Testing instructions
```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_intent_route tests.test_orchestrate tests.test_orch_e2e tests.test_buffer_nowake_sequence -q
.venv/bin/python -m unittest tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q
.venv/bin/python scripts/eval_laya_routes.py
.venv/bin/python scripts/eval_laya_routes.py --split heldout
./scripts/smoke_ui_launch.sh
```

### Tester checklist
1. Manual Run without wake (“explain transformers”) → Qwen panel; no tool.
2. Manual Run “don't open Chrome” → Qwen answer; tools never execute.
3. Always Listening without wake → no dispatch (buffer may grow if Temporal on).
4. Always Listening “VEGA, open Chrome” → local_tool Preview/Execute.
5. Details JSON shows `route=llm` / `local_tool` without prompt dumps.

## Test report

1. **Date/time (UTC):** start 2026-12-12 13:10:03 UTC; end 2026-12-12 13:10:16 UTC. Log window: `logs/vega.log` ~14:10 local (+01:00) during unit/orch packs + smoke.
2. **Environment:** local macOS VEGA Pre-PoC; branch `main` @ `ffea2b1` (v0.0.62); venv `.venv`; Ollaya `http://127.0.0.1:11435` HTTP 200; no Docker / no `BASE_URL`.
3. **What was tested:** LLM-first router cleanup — `route_request` / CommandService paths, soft Laya miss → llm, negation non-exec, Manual Run without wake, route eval JSONL (all + heldout), required unit suites, smoke UI launch.
4. **Results:**
   - `unittest tests.test_intent_route tests.test_orchestrate tests.test_orch_e2e tests.test_buffer_nowake_sequence` — **PASS** — `Ran 55 tests in 0.112s` OK
   - `unittest tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order` — **PASS** — `Ran 31 tests in 0.004s` OK
   - Soft Laya miss / unknown → Qwen (no silent dump) — **PASS** — `ClassifyRouteTests.test_soft_laya_miss_defaults_to_llm` + `DispatchBoundaryTests` soft-miss case OK
   - Negation / unsupported still block tools — **PASS** — `CommandServiceGeneralTests.test_negation_does_not_execute` + acceptance utterances incl. `don't open Chrome` → `ROUTE_LLM`
   - No required special phrase to reach LLM / Manual Run without wake — **PASS** — `OperatorSequenceTests.test_manual_run_without_wake_routes` OK
   - `scripts/eval_laya_routes.py` (all) — **PASS** — `n=158 correct=158 accuracy=1.000` (llm 119/119, local_tool 39/39)
   - `scripts/eval_laya_routes.py --split heldout` — **PASS** — `n=32 correct=32 accuracy=1.000` (llm 24/24, local_tool 8/8)
   - `./scripts/smoke_ui_launch.sh` — **PASS** — `SMOKE OK: UI launched without Cocoa abort (exit=0)`
   - Live mic Always Listening checklist items 3–4 — **PASS (automated)** — covered by wake/buffer/orch unit suite; no interactive mic session this run
5. **Overall:** **PASS**
6. **Product owner feedback:** Router cleanup holds: soft Laya misses and chat go to Qwen, tools stay gated, and route eval is clean at 158/158 and 32/32 heldout. Smoke launch is green on v0.0.62; ready to close this FEAT and proceed to Jarvis wake verification.
7. **URLs tested:** N/A — no browser
8. **Relevant log excerpts:**
```text
# route unit suites
Ran 55 tests in 0.112s
OK
Ran 31 tests in 0.004s
OK

# eval
split=all n=158 correct=158 accuracy=1.000
split=heldout n=32 correct=32 accuracy=1.000

# smoke
SMOKE OK: UI launched without Cocoa abort (exit=0)

# logs/vega.log (smoke window)
{"ts": "2026-12-12T14:10:08.977+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 7837, "version": "0.0.62"}
```

**GitHub:** Issue #0 is a local sentinel placeholder — no GH comment/labels updated.

