# Phase 2 — Laya simplification & VEGA LLM orchestration

**Status:** Sentinel plan (2026-12-12). Scope: VEGA ↔ Laya ↔ Qwen only. **No VEMA/Maestro.**

## Design principle

| Actor | Responsibility |
|-------|----------------|
| **Laya** | Binary first stage: **local tool** vs **delegate to LLM**. Keeps detailed macOS tool catalogue + safeguards. Does **not** manage conversational context or split general/context/chat. |
| **VEGA** | Orchestrator: retrieve/prepare context, call Qwen (≤3), validate structured JSON, expand context, finalize UI answer. |
| **Qwen** | Structured answers only. Never tools, filesystem, shell, or Maestro. |

## Current → target

| Today (FEAT 2401) | Target |
|-------------------|--------|
| Top routes: `local_tool` / `llm_general` / `llm_context` / `unknown` | `local_tool` / `llm` / `unknown` (hard reject / negation of tools) |
| Separate `answer_general_query` vs `answer_context_query` | One orchestration loop; context always prepared by VEGA when buffer usable |
| Free-text Qwen replies | JSON Schema: `complete` \| `need_more_context` \| `insufficient_context` |
| Single-shot retrieve (`retrieve_recent_cluster`) | Hybrid: min fragments + char budgets + hard_gap |
| Response Panel: generating/completed/failed | + Thinking / Retrieving more context / Finalizing |

## Structured response contract

```json
{"status": "complete", "answer": "..."}
{"status": "need_more_context", "answer": null}
{"status": "insufficient_context", "answer": "..."}
```

Malformed JSON / timeout / Ollama failure → application error (not a successful panel answer). UI shows **only** final validated `answer`.

## Retrieval defaults (conversational content only)

```text
MIN_FRAGMENTS = 5
TARGET_CONTEXT_CHARS = 3200   # ~800 est. tokens @ 4 chars/token
MAX_INITIAL_CONTEXT_CHARS = 5600  # ~1400 est. tokens
ESTIMATED_CHARS_PER_TOKEN = 4
MAX_LLM_ITERATIONS = 3
```

Do not pad to hit targets. Respect hard_gap / retention / disabled buffer. Validate char/token ratio vs Ollama metrics in FEAT 2506.

## Orchestration loop (hard cap 3)

1. Hybrid initial retrieve → Qwen. `complete` → done. `need_more_context` → expand.
2. Expanded context → Qwen. Same.
3. Final call with **trusted** VEGA “FINAL ITERATION” instruction (not from transcript). Must return `complete` or `insufficient_context`. If still `need_more_context` / garbage → safe fallback, **no 4th call**.

## Safety (unchanged / reinforced)

- Wake word still required for tools/LLM asks; ambient typed/AL lines may buffer only.
- Buffer text = untrusted data; never system instructions.
- Negation / unsupported tools never execute via LLM path.
- No hidden background LLM; no transcript dumps in ordinary logs.

## FEAT map

| ID | Focus |
|----|--------|
| 2501 | Simplify Laya → tool vs LLM (+ regression) |
| 2502 | Hybrid initial context retrieval |
| 2503 | Structured Qwen JSON schema + client validation |
| 2504 | Bounded orchestration loop (≤3) |
| 2505 | Response Panel lifecycle + diagnostics |
| 2506 | E2E / performance / acceptance suite |

Amend docs: `laya_intent_router.md`, `phase2_ollama.md`, `phase2_temporal_context.md`. Do not reopen VEMA FEATs.
