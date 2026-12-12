# FEAT-0-20261212-2508-vega-identity-prompts

## GitHub Issue
- **Number:** 0
- **Title:** VEGA core identity & split trusted system prompts
- **Labels:** `phase2,llm,identity,prompt,sentinel`
- **Created:** 2026-12-12

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P0
- **Depends on:** FEAT 2507 CLOSED (three-layer payload + vega_llm_system_v1)
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`
- **Source:** Operator brief — Core Identity & System Prompt Architecture (2026-12-12)
- **Amends:** `context/prompts/vega_llm_system_v1.txt` + `_load_system_prompt` assembly in `context/orchestrate.py`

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

## Acceptance Criteria
- [ ] User-facing answers speak as VEGA (not “I am Qwen”) unless asked about the model
- [ ] “What model?” cites configured Ollama tag truthfully
- [ ] No invented Maestro / permanent memory / unrestricted Mac control
- [ ] Historical injection cannot redefine identity
- [ ] Structured schema + ≤3 orchestration unchanged
- [ ] Local tools still skip LLM
- [ ] Prompt assembly cached; version visible in diagnostics
- [ ] Offline unit tests green; ES/EN natural replies checked

## Testing instructions (020)
1. unittest prompt assembly + identity regression mocks
2. Live: who are you / what model / remember everything / Maestro / don’t open Chrome (tool path)
3. Confirm Details diagnostics show prompt version
