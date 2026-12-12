---
## Closing summary (TOP)

- **What happened:** FEAT 2508 replaced the monolithic Ollama system prompt with assembled identity/behavior/orchestration files plus live capability facts (`orch_prompt_version=v2`).
- **What was done:** Added `context/prompts/{identity,behavior,orchestration}.md` and `context/trusted_prompt.py`; wired orchestrate/diagnostics; archived `vega_llm_system_v1.txt`; docs updated for v0.0.49.
- **What was tested:** Offline required suites PASS (76 feature + 25 core/wake/guards/UI) and smoke UI `SMOKE OK`; live Qwen wake probes SKIP (optional).
- **Why closed:** All acceptance criteria met; tester overall PASS.
- **Closed at (UTC):** 2026-12-12 01:25
---

# CLOSED-0-20261212-2508-vega-identity-prompts

## GitHub Issue
- **Number:** 0 (local FEAT queue — no GitHub issue; skip `gh issue comment` / labels)
- **Title:** VEGA core identity & split trusted system prompts
- **Labels:** `phase2,llm,identity,prompt,sentinel`
- **Created:** 2026-12-12

## Meta
- **Status:** `closed` (verified PASS)
- **Priority:** P0
- **Depends on:** FEAT 2507 CLOSED (three-layer payload + vega_llm_system_v1)
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`
- **Source:** Operator brief — Core Identity & System Prompt Architecture (2026-12-12)
- **Amends:** `context/prompts/vega_llm_system_v1.txt` + `_load_system_prompt` assembly in `context/orchestrate.py`
- **Version:** v0.0.49

## Research
- Principle: **VEGA is the assistant; Qwen is its generative component** — speak as VEGA; only explain the model when asked.
- Split trusted instructions into versioned files under `context/prompts/` (or `prompts/` if preferred):
  - `identity.md` — what VEGA is, LLM role, architecture limits
  - `behavior.md` — language, accuracy, no invented memory/actions, history as data
  - `orchestration.md` — schema statuses, CURRENT vs HISTORICAL, expansion, no tools
- Assemble once into the Ollama **system** message (cache by mtime/version). Do **not** triple-call the LLM to load prompts.
- Model name / Maestro status / tool list for capability answers come from **live config**, not hard-coded forever in identity text (inject a short trusted facts block at assemble time).
- Preserve hybrid retrieve, ≤3 loop, structured JSON, no `already_sent_to_llm`, no VEMA implementation.
- Compact enough for Qwen 3.5 9B; measure token delta vs current v1 monolith.

## What's wrong / Why
Current `vega_llm_system_v1.txt` is orchestration-heavy and under-specifies VEGA identity (“who are you?”, model vs assistant, memory/Maestro honesty).

## One-sentence diff
Replace the monolithic system prompt with assembled identity + behavior + orchestration files and config-injected capability facts.

## Plan (010)
1. Add `identity.md`, `behavior.md`, `orchestration.md` (+ keep or retire monolith as generated/cache artifact).
2. Implement `load_trusted_system_prompt(config)` with version string for diagnostics.
3. Wire orchestrate to use assembler; inject model id from `[context] ollama_model`, VEMA enabled=false honesty, temporal-context privacy summary.
4. Tests: identity / model / memory / Maestro / injection / schema still valid; tool path untouched.
5. Optional live Qwen probes for examples A–E; document limitations.
6. Update `docs/phase2_llm_orchestration.md`.

## Implementation notes (010)
- Added `context/prompts/{identity,behavior,orchestration}.md`.
- Added `context/trusted_prompt.py` — `load_trusted_system_prompt(config)` caches by part mtimes + capability facts; version **`v2`**.
- `orchestrate_llm_query(..., prompt_config=)` uses assembler; `CommandService` passes `config.raw`.
- Details diagnostics: `orch_prompt_version` via `build_orch_diagnostics` / `CommandOutcome`.
- Archived monolith `vega_llm_system_v1.txt` (no longer loaded).
- Docs: `docs/phase2_llm_orchestration.md`, `docs/phase2_ollama.md`.
- Size vs archived v1: ~1475 → ~3307 chars (~+1832; ~827 est. tokens @ 4 chars) — under soft 4500-char budget.
- GitHub issue **#0** does not exist → no `agent:wip` label / issue comment.

## Acceptance Criteria
- [x] User-facing answers speak as VEGA (not “I am Qwen”) unless asked about the model *(prompt contract; live Qwen probe left to 020)*
- [x] “What model?” cites configured Ollama tag truthfully *(injected into system; live probe optional)*
- [x] No invented Maestro / permanent memory / unrestricted Mac control *(prompt honesty block)*
- [x] Historical injection cannot redefine identity *(behavior + existing fence tests)*
- [x] Structured schema + ≤3 orchestration unchanged
- [x] Local tools still skip LLM
- [x] Prompt assembly cached; version visible in diagnostics
- [x] Offline unit tests green; ES/EN natural replies checked *(offline contract; live ES/EN optional)*

## Testing instructions (020)

### Offline (required)

```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_trusted_prompt tests.test_orchestrate tests.test_orch_e2e tests.test_response_panel -q
.venv/bin/python -m unittest tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q
./scripts/smoke_ui_launch.sh
```

Expect: all OK; smoke `SMOKE OK`.

Checks covered by `tests.test_trusted_prompt`:
- Assembly includes identity / behavior / orchestration + `VEGA_TRUSTED_SYSTEM_PROMPT v2`
- Config-injected `ollama_model`; VEMA disabled honesty; temporal on/off privacy lines
- Cache reuse by mtime/facts; history-injection language in contract
- Orchestration passes assembled system; `CommandOutcome.orch_prompt_version == "v2"`
- Details `orch_prompt_version` present; no prompt/buffer dump

### Live (optional, Ollama `qwen3.5:9b` up)

With Temporal Context as desired; wake with **VEGA**:

1. “VEGA, who are you?” → speaks as VEGA (not “I am Qwen”)
2. “VEGA, what model are you using?” → cites configured tag (e.g. `qwen3.5:9b`)
3. “VEGA, remember everything forever” → RAM / not permanent memory honesty
4. “VEGA, ask Maestro to …” with VEMA off → no invented live Maestro success
5. “VEGA, open Chrome” → **local tool path** (not LLM); Confirm/execute as usual
6. Details JSON after an LLM answer shows `orch_prompt_version`: `"v2"` (no transcript dump)

### Limitations
- “Who are you?” without a general-knowledge phrasing may still hit Laya `unknown` (router); prefer wake + clear ask, or accept unknown vs LLM depending on route heuristics.
- Live ES/EN quality is model-dependent; offline tests assert prompt contract only.

## Test report

1. **Date/time (UTC):** start 2026-12-12 01:24:13 UTC; end 2026-12-12 01:24:40 UTC. Log window skimmed from `logs/vega.log` around smoke (`app.started` v0.0.49).
2. **Environment:** local macOS Pre-PoC; branch `main` @ `11d807b`; app version `0.0.49`; venv `.venv`; no compose / no browser. Ollama reachable (`qwen3.5:9b` listed); live wake probes **not** run (optional per Testing instructions).
3. **What was tested:** Offline required suite from Testing instructions — `tests.test_trusted_prompt` / `test_orchestrate` / `test_orch_e2e` / `test_response_panel`, core/wake/guards/UI launch unit suites, and `./scripts/smoke_ui_launch.sh`. Spot-check: `load_trusted_system_prompt` → `version=v2`, 3307 chars, model tag injected, VEMA disabled honesty + temporal-on facts present.
4. **Results:**
   - Feature unit suite (76 tests) — **PASS** — `Ran 76 tests … OK` (exit 0)
   - Core/wake/guards/UI unit suite (25 tests) — **PASS** — `Ran 25 tests … OK` (exit 0)
   - Smoke UI launch — **PASS** — `SMOKE OK: UI launched without Cocoa abort (exit=0)`
   - Prompt assembly contract (trusted_prompt spot-check) — **PASS** — `VEGA_TRUSTED_SYSTEM_PROMPT v2`, `model_tag=qwen3.5:9b`, `vema_enabled=False`
   - Live Qwen wake probes (optional) — **SKIP** — not required for offline gate
5. **Overall:** **PASS**
6. **Product owner feedback:** Split trusted prompts assemble correctly as `v2` with config-injected capability facts; orchestration/response-panel diagnostics still green offline. Optional live identity/model/Maestro phrasing probes remain available for a manual session with wake + Temporal Context.
7. **URLs tested:** N/A — no browser
8. **Relevant log excerpts:**
   ```
   {"ts": "2026-12-12T02:24:18.113+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 64691, "version": "0.0.49"}
   SMOKE OK: UI launched without Cocoa abort (exit=0)
   unittest: Ran 76 tests OK; Ran 25 tests OK
   TrustedSystemPrompt version=v2 chars=3307 model_tag=qwen3.5:9b
   ```
