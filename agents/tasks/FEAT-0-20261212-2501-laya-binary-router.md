# FEAT-0-20261212-2501-laya-binary-router

## GitHub Issue
- **Number:** 0
- **Title:** Simplify Laya to binary router (local_tool vs llm)
- **Labels:** `phase2,laya,routing,sentinel`
- **Created:** 2026-12-12

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P0
- **Depends on:** FEAT 2401/2402 CLOSED
- **Sentinel watch:** `sentinel-vega-llm-orch-20261212`
- **Source:** Operator brief — Laya Routing Simplification (2026-12-12)
- **Amends:** FEAT 2401 top-level routes (collapse llm_general/llm_context into llm)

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

## Acceptance Criteria
- [ ] "VEGA, open Chrome" → local_tool, no Qwen
- [ ] "VEGA, explain transformers" → llm (no Laya context subclass)
- [ ] "VEGA, what was I saying?" → llm (not a separate Laya context route)
- [ ] "VEGA, don't open Chrome" → no Chrome execution
- [ ] Thresholds not silently lowered
- [ ] Offline unit/eval green; VEMA code paths not required for this FEAT

## Testing instructions (020)
1. unittest intent_route + core tool regression
2. eval_laya_routes on updated labels
3. Manual typed: tool vs LLM examples from brief
