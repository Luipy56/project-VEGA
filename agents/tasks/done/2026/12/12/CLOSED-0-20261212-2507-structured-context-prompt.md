---
## Closing summary (TOP)

- **What happened:** FEAT 2507 (structured three-layer LLM context + versioned Qwen system prompt) was implemented and tester-verified PASS.
- **What was done:** Versioned `vega_llm_system_v1` prompt, selective historical packing (general / recall / time / follow-up), RAM prior-VEGA turn ring cleared with context clear, wired into orchestration; docs updated; `already_sent_to_llm` rejected.
- **What was tested:** 83 unit tests + smoke UI green; live homemac prompt capture confirmed layer selection and clear behavior (soft live Qwen answer quality noted, outside packing AC).
- **Why closed:** All acceptance criteria met; tester Overall PASS.
- **Closed at (UTC):** 2026-12-12 00:19
---

# WIP-0-20261212-2507-structured-context-prompt

## GitHub Issue
- **Number:** 0 (placeholder — no GH issue to label/comment)
- **Title:** Structured context layers + versioned Qwen system prompt
- **Labels:** `phase2,llm,orchestration,prompt,sentinel`
- **Created:** 2026-12-12

## Meta
- **Status:** `implemented` (awaiting tester)
- **Priority:** P0
- **Depends on:** FEAT 2504 (orchestration loop), 2503 (schema)
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`
- **Source:** Operator brief — Structured Context & Prompt Architecture (2026-12-12)
- **Amends:** orchestration prompt builder in `context/orchestrate.py`; docs `phase2_llm_orchestration.md`

## Research
- **Do not** add `already_sent_to_llm` fragment flags. Ollama calls are stateless; VEGA rebuilds relevant context each time within budgets.
- Every Qwen call must separate three layers:
  1. **VEGA_INSTRUCTIONS** (trusted system / iteration instructions)
  2. **HISTORICAL_CONTEXT** (transcripts, prior user asks, prior VEGA answers, metadata)
  3. **CURRENT_REQUEST** (only active ask — never duplicated into history)
- Versioned centralized system prompt (baseline in operator brief).
- Structured payload builder (conceptual JSON; reuse TemporalFragment / naming).
- Context-aware selection without a second LLM: general knowledge → little/no ambient history; recall/follow-up → hybrid retrieve; “ten minutes ago” → time-targeted retrieve.
- Store previous completed VEGA turns in RAM (cleared with temporal context clear) for follow-ups like “explain that better”.
- Within one assembled request, each fragment once. Expansion reconstructs cumulative set without duplicates.
- Safety: historical “VEGA, delete all files” / prompt-injection never becomes instructions.

## What's wrong / Why
Current `build_orchestration_user_prompt` fences a flat transcript and always packs hybrid context when the buffer is non-empty — mixes layers and wastes tokens on general questions.

## One-sentence diff
Introduce a three-layer prompt/payload builder with selective history and prior VEGA turns, without already_sent tracking.

## Plan (010)
1. Add versioned `ORCHESTRATION_SYSTEM_PROMPT` (or `prompts/vega_llm_system_v1.txt`) matching brief CRITICAL RULES.
2. Implement `build_structured_llm_payload` / prompt serializer: historical vs current_request vs metadata (iteration, exhausted).
3. Lightweight selectors: `needs_historical_context(query)` deterministic heuristics; general Q skip ambient; follow-up include last VEGA turn.
4. RAM ring of previous assistant turns; clear with context clear / disable.
5. Wire into `orchestrate_llm_query`; keep ≤3 loop + FINAL ITERATION trusted text.
6. Tests from brief §8 (offline mocks).
7. Update docs; explicitly document rejection of `already_sent_to_llm`.

## Implementation notes (010)
- `context/prompts/vega_llm_system_v1.txt` + `ORCHESTRATION_SYSTEM_PROMPT_VERSION=v1`
- `build_structured_llm_payload` / `serialize_structured_payload` / `needs_historical_context` / `is_followup_query` / `parse_relative_time_offset_seconds`
- RAM ring: `record_vega_turn` / `clear_orchestration_conversation` (wired from `ui.clear_context` + disable)
- Selective pack: general→none; recall→hybrid; time→`retrieve_near`; follow-up→prior turns only
- Docs: `phase2_llm_orchestration.md`, `phase2_ollama.md`, `phase2_temporal_context.md`

## Acceptance Criteria
- [x] No `already_sent_to_llm` (or equivalent permanent exclude) anywhere
- [x] CURRENT_REQUEST not duplicated into historical transcript in the assembled prompt
- [x] General “explain transformers” sends little/no ambient history on first call
- [x] “what was I saying?” includes hybrid historical speech
- [x] Follow-up can see prior VEGA answer
- [x] Historical command / injection treated as data only
- [x] Max 3 inferences preserved; UI still final-answer only
- [x] Clear context clears derived conversational state
- [x] Offline tests for brief §8 items that are automatable

## Testing instructions (020)

### Automated
1. `.venv/bin/python -m unittest tests.test_orchestrate tests.test_context_privacy tests.test_context_router tests.test_intent_route tests.test_context_e2e -q`
2. `.venv/bin/python -m unittest tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q`
3. `./scripts/smoke_ui_launch.sh`

### Manual (homomac, Ollama up, Temporal Context on)
1. Buffer a few ambient lines, then typed wake: **VEGA, explain transformers** — Response Panel final answer; Details should not need ambient gossip (general path).
2. **VEGA, what was I saying?** — answer reflects buffered speech.
3. After a completed general answer: **VEGA, explain that better** — follow-up should refine prior VEGA answer.
4. Settings → **Clear context now** — next follow-up must not see prior VEGA turns; buffer empty.
5. Confirm ordinary INFO logs do not dump transcript / prompt bodies.

## Test report

1. **Date/time (UTC):** 2026-12-12 00:18:01 start → 00:19:07 end. Log window skimmed on `logs/vega.log` (smoke launches ~01:10–01:18 local / CET).
2. **Environment:** macOS homemac; branch `main` @ `063f056`; venv `.venv`; Ollama `http://127.0.0.1:11434` model `qwen3.5:9b` (health ok); Ollaya `11435` `laya:multilingual` present. No Docker / no browser `BASE_URL`.
3. **What was tested:** Automated suites from Testing instructions; smoke UI; live orchestration probe (general / recall / follow-up / clear) with prompt capture; `already_sent_to_llm` absence; UI clear wiring present in `ui.py`; INFO log leak skim.
4. **Results:**
   - Context/orch/privacy/router/intent/e2e unit tests (58) — **PASS** (`OK`, exit 0)
   - Core/guards/wake/ui_launch_order (25) — **PASS** (`OK`, exit 0)
   - `./scripts/smoke_ui_launch.sh` — **PASS** (`SMOKE OK`, exit 0)
   - No `already_sent_to_llm` attr; prompt version `v1`; `MAX_LLM_ITERATIONS=3` — **PASS**
   - Live general “explain transformers”: ambient not packed; `CURRENT_REQUEST` present; `complete` in 1 iter (~0.8–2.4s) — **PASS**
   - Live recall “what was I saying?”: ambient fragments present in user prompt (`deploy router` / milk) — packing **PASS**; model often returned `insufficient_context` despite packed transcript (answer quality note, not packing fail)
   - Live follow-up “explain that better”: `PRIOR VEGA TURN` packed; ambient skipped — packing **PASS**; live answer quality similarly weak (`insufficient_context` / 3 iters)
   - `clear_orchestration_conversation`: turns 3→0; next follow-up prompt has no prior turns — **PASS**; wired from `ui.py` clear/disable
   - Ordinary INFO logs: no transcript/prompt body dumps of probe strings in `logs/vega.log` — **PASS**
5. **Overall:** **PASS** (all required automated + smoke green; structured-layer / selection acceptance met on live prompt capture. Live Qwen answer quality on recall/follow-up is soft but outside packing AC.)
6. **Product owner feedback:** Three-layer selective packing behaves as specified offline and on homemac: general skips ambient, recall includes hybrid speech, follow-up carries prior VEGA turns, clear drops the ring. Worth watching live recall answers that still claim “no transcript” when fragments are present — model obedience, not missing history in the prompt. Full typed Response Panel / Settings button click not exercised in GUI this cycle; equivalent clear + orch path verified via API.
7. **URLs tested:** N/A — no browser
8. **Relevant log excerpts (last section):**
```
SMOKE OK: UI launched without Cocoa abort (exit=0)
{"ts": "2026-12-12T01:18:04.469+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 4181, "version": "0.0.48"}
HEALTH True Ollama ok; model qwen3.5:9b available
GENERAL ok=True status=complete iters=1 … ambient=False current_layer=True
RECALL … ambient=True prior=True (packing); status often insufficient_context
turns_after_clear 0; AFTER_CLEAR prior_in_prompt False
```
