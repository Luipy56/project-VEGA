---
## Closing summary (TOP)

- **What happened:** FEAT 2401 delivered a lightweight top-level Laya intent router so general questions reach Qwen while macOS tools and negations stay on their existing safe paths.
- **What was done:** Added `context/intent_route.py` plus general Qwen wiring in the command path, labelled route datasets (158 + 32 held-out), offline eval harness, docs, and Response Panel / Details diagnostics for route + confidence; shipped as v0.0.37 without lowering Laya thresholds.
- **What was tested:** 67 related unit tests, route eval 158/158 and held-out 32/32, smoke UI, and live accept/reject probes including Qwen Response Panel — overall **PASS**.
- **Why closed:** All acceptance criteria met; tester reported PASS with no silent threshold changes.
- **Closed at (UTC):** 2026-12-11 22:20
---

# FEAT-0-20261211-2401-laya-intent-router

## GitHub Issue
- **Number:** 1
- **URL:** https://github.com/Luipy56/project-VEGA/issues/1
- **Title:** Laya lightweight intent router (local_tool / llm_general / llm_context / unknown)
- **Labels:** `phase2,laya,routing,llm,qwen,sentinel,agent:wip`
- **Created:** 2026-12-11

## Meta
- **Status:** `closed` (tester PASS)
- **Priority:** P0 — enables reliable manual Laya → Qwen → Response Panel testing
- **Depends on:** FEAT 2301 CLOSED (VEGA Response Panel); FEAT 2201 CLOSED (qwen3.5:9b)
- **Sentinel watch:** `sentinel-vega-laya-router-20261211`
- **Source:** Operator brief — Laya Intent Routing Improvement (2026-12-11)
- **Version:** `0.0.37`

## Research
- Today: Laya/`decision.py` classifies detailed macOS tool intents; after non-accept, `context/router.py` only handles a **narrow** context allowlist + optional VEMA stub. General questions never reach Qwen.
- Keep the existing detailed macOS intent catalogue. Add a **lightweight top-level route** before/around tool accept:
  - `local_tool` — existing predefined macOS actions (current Laya catalogue path)
  - `llm_general` — general Q&A / explanations / conversational (→ Qwen 3.5 9B, no tools)
  - `llm_context` — needs temporal buffer (→ retrieve + Qwen; expand beyond phrase allowlist carefully)
  - `unknown` — unsupported, ambiguous, non-actionable (no execution)
- Maestro/VEMA delegation stays separate until VEMA is ready (do not fold into these four as “executed”).
- Investigate Ollaya/Laya: better decision criteria + calibration on labelled data first; **fine-tune only if technically supported and justified**. Adding examples ≠ fine-tuning.
- Display LLM answers via VEGA Response Panel (2301). Surface route + confidence + final result for developer inspection.

## What's wrong / Why
Natural voice like “explain what a transformer is” never reaches Qwen; only narrow context phrases do. Manual Qwen testing via voice is blocked.

## One-sentence diff
Make Laya VEGA’s lightweight intent router so local tools, general LLM, and context LLM paths are distinct and safe.

## Plan (010)
1. Review `decision.py`, intents catalogue, `context/router.py`, wake path in `ui.py` / command service, and Response Panel hooks — do not break Preview/Execute or wake-word gates.
2. Define top-level route enum + mapping from existing Laya accepts → `local_tool`; design how rejects/unknowns split into `llm_general` / `llm_context` / `unknown` without silently lowering confidence thresholds.
3. Build labelled dataset **≥100–150** examples (mostly Spanish, English coverage): spoken style, paraphrases, wake variants, ASR errors, context Qs, general knowledge, unsupported, negations/unsafe, ambiguous/multi-intent. Keep a **held-out eval set**.
4. Calibrate routing on train split; document approach (criteria vs optional fine-tune). No silent threshold cuts.
5. Wire: `local_tool` → existing macOS pipeline; `llm_general` → Qwen (`think=false`); `llm_context` → temporal retrieve + Qwen; never execute from untrusted context or `unknown`.
6. Show LLM text in Response Panel; expose route, confidence, and result in diagnostics/UI for developers.
7. Regression tests for existing commands + new route cases; bump version/CHANGELOG.

**Out of scope:** Live Maestro transport; VEMA protocol changes; TTS/streaming/chat history; pulling extra models; lowering confidence thresholds to “make it work”.

## Implementation notes (010)
- Added `context/intent_route.py` (`classify_top_level_route`) + `answer_general_query` in `context/router.py`.
- Expanded context reminder phrases carefully (train-of-thought / “se me fue el hilo” / etc.).
- Wired in `CommandService.process_text`: Laya accept → `local_tool`; reject → context / VEMA / general / unknown.
- `CommandOutcome.route` / `route_confidence` / `route_reason` exposed in Details JSON.
- Dataset: `tests/eval_laya_routes.jsonl` (158) + `tests/eval_laya_routes_heldout.jsonl` (32).
- Offline harness: `scripts/eval_laya_routes.py` — **158/158 (1.000)** all; **32/32 heldout**.
- Docs: `docs/laya_intent_router.md`. Approach = lexical/heuristic post-reject routing; **no** Laya threshold changes; **no** fine-tune.
- Version bumped to **0.0.37**.

## Acceptance Criteria
- [x] “VEGA, open Chrome” → Chrome via existing tool pipeline (`local_tool`) — wired; mocked unit coverage
- [x] “VEGA, explain what a transformer is” → Qwen reply visible in Response Panel (`llm_general`) — wired + unit
- [x] “VEGA, what was I saying?” → retrieve + Qwen concise reminder (`llm_context`) — existing path + expanded phrases
- [x] “VEGA, don’t open Chrome” → no Chrome execution (`unknown` / negation path) — unit
- [x] Labelled dataset ≥100–150 with independent eval set checked in (path documented)
- [x] Routing accuracy + regression report for existing macOS intents — offline 100% labelled; unit suite green
- [x] Route + confidence + result inspectable in UI/diagnostics
- [x] Offline unit tests green; no silent confidence threshold lowering

## Testing instructions (020)

### Automated
```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_intent_route tests.test_response_panel \
  tests.test_context_router tests.test_core tests.test_laya_guards tests.test_wake \
  tests.test_ui_launch_order tests.test_context_e2e -q
.venv/bin/python scripts/eval_laya_routes.py
.venv/bin/python scripts/eval_laya_routes.py --split heldout
./scripts/smoke_ui_launch.sh
```
Coder observed: 67 related unittests OK; route eval 158/158 and heldout 32/32; smoke UI OK.

### Manual (typed or voice; Ollaya + Ollama up)
1. Preview/Execute **open Chrome** / **abre Chrome** → `local_tool` / Chrome path unchanged; Details show `route: local_tool`.
2. **explain what a transformer is** / **explica qué es un transformer** → Response Panel Qwen answer; `route: llm_general`; no tool dispatch.
3. With temporal context enabled + buffer speech: **what was I saying?** / **qué estaba diciendo** → reminder; `route: llm_context`.
4. **don't open Chrome** / **no abras Chrome** → Rejected / `unknown`; Chrome must not open.
5. Confirm Details JSON includes `route`, `route_confidence`, `route_reason`.
6. Confirm VEMA phrases still use Maestro path when VEMA enabled (separate from the four).

## Test report

1. **Date/time (UTC):** start `2026-12-11 22:18:17 UTC` → end `2026-12-11 22:19:13 UTC`. Log window skimmed on `logs/vega.log` (smoke `app.started` v0.0.37 at local 23:18).
2. **Environment:** macOS local Pre-PoC; branch `main` @ `caadf91` (+ uncommitted FEAT 2401 working tree); synced via `./scripts/git-sync-development.sh`; Python `.venv`; Ollaya `http://127.0.0.1:11435` (`laya:multilingual`); Ollama `http://127.0.0.1:11434` (`qwen3.5:9b`); version `0.0.37`. No compose / no production deploy.
3. **What was tested:** Automated suite from Testing instructions (intent_route + response_panel + context_router + core + laya_guards + wake + ui_launch_order + context_e2e); offline route eval all + heldout; smoke UI; live classify + CommandService + real Qwen for acceptance utterances; Details JSON field presence; VEMA remains outside the four routes.
4. **Results:**
   - Unittest suite (67 tests): **PASS** — `Ran 67 tests in 0.007s` OK.
   - `scripts/eval_laya_routes.py` (all): **PASS** — `n=158 correct=158 accuracy=1.000` (local_tool 39, llm_general 48, llm_context 26, unknown 45).
   - `scripts/eval_laya_routes.py --split heldout`: **PASS** — `n=32 correct=32 accuracy=1.000`.
   - `./scripts/smoke_ui_launch.sh`: **PASS** — `SMOKE OK: UI launched without Cocoa abort (exit=0)`; log `app.started` version `0.0.37`.
   - Dataset size: **PASS** — `tests/eval_laya_routes.jsonl` 158 rows; heldout file 32 rows (≥100 / independent set).
   - Acceptance routes (EN/ES classify): **PASS** — open/abre Chrome→`local_tool`; explain/explica transformer→`llm_general`; what was I saying / qué estaba diciendo→`llm_context`; don't open / no abras Chrome→`unknown`.
   - Live `llm_general` → Qwen + Response Panel: **PASS** — `answer_general_query` + `CommandService.process_text` with real Ollama; `route=llm_general`, `executed=False`, `dispatch` not called; panel `source=qwen`, `show_answer=True`.
   - Negation no tool dispatch: **PASS** — `don't open Chrome` → `Rejected` / `route=unknown` / `dispatch=False`.
   - Details diagnostics: **PASS** — `ui.py` Details JSON includes `route`, `route_confidence`, `route_reason` (live outcomes carry all three).
   - VEMA separation: **PASS** — “ask Maestro to summarize” classifies as `unknown` among the four with reason `vema/maestro delegation (separate path)`.
   - No silent threshold lowering: **PASS** — `decision.py` / `guards.py` / `intents.json` unchanged in this working tree; routing is post-reject heuristics only.
5. **Overall:** **PASS**
6. **Product owner feedback:** Top-level Laya routing is ready for manual Liquid Glass exercise: general questions reach Qwen into the Response Panel, tools stay on the existing path, negations stay non-executing, and offline accuracy is 100% on train+heldout. Operator can still click through Preview/Execute once in the UI for visual Details JSON; automation already proves the data path on v0.0.37.
7. **URLs tested:** N/A — no browser (local pywebview / CLI probes only). Services: `http://127.0.0.1:11434/api/tags`, `http://127.0.0.1:11435/api/tags`.
8. **Relevant log excerpts:**
```text
Ran 67 tests in 0.007s
OK
dataset=.../tests/eval_laya_routes.jsonl
split=all n=158 correct=158 accuracy=1.000
split=heldout n=32 correct=32 accuracy=1.000
SMOKE OK: UI launched without Cocoa abort (exit=0)
{"ts": "2026-12-11T23:18:21.139+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 19429, "version": "0.0.37"}
LIVE SPOT: local_tool Preview; llm_general Completed/qwen; unknown Rejected (no dispatch); VEMA among-four=unknown
```
