# Plan: VEGA 0.0.130 — Modular prompt loading (separate from VEMA safety)

**Do not combine with 0.0.129 VEMA gates.** Ship 0.0.129 acceptance first.

## Goal

Replace the monolithic `pydantic_ai.md` + always-on tool schemas with Maestro-like packs using **native** Pydantic AI (`AgentInstructions` callables, `FilteredToolset` / `DynamicToolset`).

## Preconditions

1. 0.0.129 human acceptance of the VEMA confirmation contract.
2. Establish baselines **before** any performance claims:
   - Actual Qwen tokenizer counts via the model tokenizer API (or `transformers` tokenizer matching the live Ollama tag). Do **not** use chars/4 estimates in release notes.
   - Cold and warm TTFT plus end-to-end latency for the five audit queries from the prompt/context architecture audit.
   - Record: machine, model tag, context window, pack set (monolith), n=10 per query, median + p95.
3. Keep Python as sole authorization for VEMA/Mac.

## Baseline capture (required artifact)

Write `docs/baseline-0.0.130-pre.md` with tables:

* Query id → tokenizer tokens (system+user+tools)
* Cold TTFT ms / warm TTFT ms / e2e ms (median, p95)

Only after that file exists may 0.0.130 claim token or latency improvements.

## Steps (reversible)

1. Split packs on disk: `core`, `mac`, `vema`, `capabilities` (assemble core by default).
2. Wire FilteredToolset so casual turns omit Maestro tools.
3. Feature flag `prompt_packs`; default off = today’s monolith.
4. Re-measure tokenizer + latency vs the pre baseline; only then tune.
5. Delete duplicate legacy prompt stacks after one path is canonical.

## Non-goals

* Meta-LLM to select packs.
* Changing SessionBindingStore / Maestro gateway.
* Weakening English or confirmation contracts.
* Any VEMA safety regress (confirm contract remains mandatory).
