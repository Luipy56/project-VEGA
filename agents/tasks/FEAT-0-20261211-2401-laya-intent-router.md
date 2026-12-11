# FEAT-0-20261211-2401-laya-intent-router

## GitHub Issue
- **Number:** 0
- **Title:** Laya lightweight intent router (local_tool / llm_general / llm_context / unknown)
- **Labels:** `phase2,laya,routing,llm,qwen,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P0 — enables reliable manual Laya → Qwen → Response Panel testing
- **Depends on:** FEAT 2301 CLOSED (VEGA Response Panel); FEAT 2201 CLOSED (qwen3.5:9b)
- **Sentinel watch:** `sentinel-vega-laya-router-20261211`
- **Source:** Operator brief — Laya Intent Routing Improvement (2026-12-11)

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

## Acceptance Criteria
- [ ] “VEGA, open Chrome” → Chrome via existing tool pipeline (`local_tool`)
- [ ] “VEGA, explain what a transformer is” → Qwen reply visible in Response Panel (`llm_general`)
- [ ] “VEGA, what was I saying?” → retrieve + Qwen concise reminder (`llm_context`)
- [ ] “VEGA, don’t open Chrome” → no Chrome execution (`unknown` / negation path)
- [ ] Labelled dataset ≥100–150 with independent eval set checked in (path documented)
- [ ] Routing accuracy + regression report for existing macOS intents
- [ ] Route + confidence + result inspectable in UI/diagnostics
- [ ] Offline unit tests green; no silent confidence threshold lowering

## Testing instructions (020)
1. Run offline unit + dataset eval harness.
2. Manual voice/typed probes for the four acceptance utterances (ES + EN variants).
3. Confirm Response Panel for LLM paths; tool path unchanged.
4. Confirm negation / unsupported do not execute.
