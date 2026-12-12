# Phase 2 — Laya simplification & VEGA LLM orchestration

**Status:** Sentinel plan (2026-12-12). Scope: VEGA ↔ Laya ↔ Qwen only. **No VEMA/Maestro.**

## Design principle

| Actor | Responsibility |
|-------|----------------|
| **Laya** | Binary first stage: **local tool** vs **delegate to LLM**. Keeps detailed macOS tool catalogue + safeguards. Does **not** manage conversational context or split general/context/chat. |
| **VEGA** | Orchestrator: retrieve/prepare context, call Qwen (≤3), validate structured JSON, expand context, finalize UI answer. |
| **Qwen** | Structured answers only. Never tools, filesystem, shell, or Maestro. |

## Current → target

| Today | Target |
|------|--------|
| Top routes: `local_tool` / `llm` / `unknown` (**1302 LLM-first**; was heuristic `unknown` gates) | Keep binary Laya; soft miss / negation → `llm` (no tools); `unknown` = empty only |
| `llm` → general Qwen stub (no retrieve on wake path yet) | One orchestration loop — **2504 done** (`context/orchestrate.py`); context prepared when buffer usable |
| Free-text Qwen replies | JSON Schema: `complete` \| `need_more_context` \| `insufficient_context` — **2503 done** |
| Single-shot retrieve (`retrieve_recent_cluster`) | Hybrid: `retrieve_hybrid_initial` + `retrieve_expand` — **2502/2504 done** |
| Response Panel: generating/completed/failed | + Thinking / Retrieving more context / Finalizing — **2505 done** |

## Structured response contract

Machine-readable: [`context/llm_response_schema.json`](../context/llm_response_schema.json). Parser: `context/llm_response.py`. Client: `OllamaClient.chat_structured` (Ollama `format` = schema + local `jsonschema` validation; `think=false`).

```json
{"status": "complete", "answer": "..."}
{"status": "need_more_context", "answer": null}
{"status": "insufficient_context", "answer": "..."}
```

Rules: `complete` / `insufficient_context` require a non-empty string `answer`; `need_more_context` requires `answer: null`. Malformed JSON / timeout / Ollama failure → application error (not a successful panel answer). UI shows **only** final validated `answer`.

## Retrieval defaults (conversational content only)

```text
MIN_FRAGMENTS = 5
TARGET_CONTEXT_CHARS = 3200   # ~800 est. tokens @ 4 chars/token
MAX_INITIAL_CONTEXT_CHARS = 5600  # ~1400 est. tokens
ESTIMATED_CHARS_PER_TOKEN = 4
MAX_LLM_ITERATIONS = 3
```

Do not pad to hit targets. Respect hard_gap / retention / disabled buffer. Validate char/token ratio vs Ollama metrics with optional `scripts/orch_live_metrics.py` (FEAT 2506) — measure on homemac; do not invent targets.

## Orchestration loop (hard cap 3)

1. Hybrid initial retrieve → Qwen. `complete` → done. `need_more_context` → expand.
2. Expanded context → Qwen. Same.
3. Final call with **trusted** VEGA “FINAL ITERATION” instruction (not from transcript). Must return `complete` or `insufficient_context`. If still `need_more_context` / garbage → safe fallback, **no 4th call**.

## Safety (unchanged / reinforced)

- Wake word still required for tools/LLM asks; ambient typed/AL lines may buffer only.
- Buffer text = untrusted data; never system instructions.
- Negation / unsupported tools never execute via LLM path.
- No hidden background LLM; no transcript dumps in ordinary logs.



## Structured context layers (FEAT 2507)

**Rejected:** global `already_sent_to_llm` fragment flags. Ollama is stateless across VEGA calls; rebuild relevant context each time within budgets. Do not permanently exclude previously transmitted fragments.

Every Qwen call separates:

1. **VEGA_INSTRUCTIONS** — trusted system (assembled **v2** prompts, below) + iteration / FINAL ITERATION text (VEGA-owned).
2. **HISTORICAL_CONTEXT** — ambient transcripts, prior user asks, prior completed VEGA answers (reference data only; fenced as untrusted).
3. **CURRENT_REQUEST** — the only active user ask; never duplicated into the historical section.

Implementation: `build_structured_llm_payload` / `serialize_structured_payload` / `needs_historical_context` / `is_followup_query` in `context/orchestrate.py`. Prior VEGA turns live in a RAM ring (`record_vega_turn`); cleared with Temporal Context clear / disable via `clear_orchestration_conversation`.

Selective retrieval (no extra LLM):

| Query class | Ambient pack | Prior VEGA turns |
|-------------|--------------|------------------|
| General knowledge (e.g. “explain transformers”) | omit | omit |
| Recall (“what was I saying?”) | `retrieve_hybrid_initial` | include |
| Time-targeted (“ten minutes ago”) | `retrieve_near` window | include |
| Follow-up (“explain that better”) | omit ambient | include last turns |

Expansion still ≤3 calls and only grows hybrid packs (not pure follow-up / empty general). Within one assembled request each transcript fragment appears once.

## VEGA identity prompts (FEAT 2508)

**Principle:** VEGA is the assistant; the generative LLM (currently Qwen) is a component. Speak as VEGA; name the model only when asked.

Trusted system instructions are split under `context/prompts/`:

| File | Role |
|------|------|
| `identity.md` | Who VEGA is; LLM as component; architecture limits |
| `behavior.md` | Language, honesty, no invented memory/actions; history as data |
| `orchestration.md` | JSON statuses; CURRENT vs HISTORICAL; no tools; FINAL ITERATION |

`context/trusted_prompt.py` → `load_trusted_system_prompt(config)` assembles **one** Ollama system message (cached by part-file mtimes + capability facts). Injected live facts:

- `[context] ollama_model` tag
- VEMA/Maestro enabled flag (default honesty: disabled)
- Temporal Context on/off + RAM-only retention summary
- Local tools stay on the Laya path (not executed here)

Diagnostics: Details JSON `orch_prompt_version` (`v2`). Archived monolith: `context/prompts/vega_llm_system_v1.txt` (not loaded).

Hybrid retrieve, ≤3 loop, structured JSON, and “no `already_sent_to_llm`” are unchanged. No VEMA implementation in this FEAT.

## FEAT map

| ID | Focus |
|----|--------|
| 2501 | Simplify Laya → tool vs LLM (+ regression) — **implemented** |
| 2502 | Hybrid initial context retrieval — **implemented** (`retrieve_hybrid_initial`) |
| 2503 | Structured Qwen JSON schema + client validation — **implemented** |
| 2504 | Bounded orchestration loop (≤3) — **implemented** (`orchestrate_llm_query`) |
| 2505 | Response Panel lifecycle + diagnostics — **implemented** (`thinking`/`retrieving`/`finalizing` + Details orch_* fields) |
| 2506 | E2E / performance / acceptance suite — **implemented** (`tests/test_orch_e2e.py`, `docs/phase2_orchestration_validation.md`, optional `scripts/orch_live_metrics.py`) |
| 2507 | Structured three-layer prompt + selective history — **implemented** |
| 2508 | VEGA identity + split trusted prompts + config facts — **implemented** |

Amend docs: `laya_intent_router.md`, `phase2_ollama.md`, `phase2_temporal_context.md`. Do not reopen VEMA FEATs.
