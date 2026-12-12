# Sentinel review — LLM orchestration (2026-12-12)

## Inspection

- FEAT 2401 left Laya owning `llm_general` vs `llm_context` via phrase allowlists; operator wants Laya **binary** only.
- Retrieval is hard_gap cluster + max_chars, not hybrid min-fragments/target-chars.
- Qwen returns free text; no structured complete/need_more_context loop.
- Response Panel exists (2301); orchestration phases + diagnostics landed in FEAT 2505.
- VEMA 2101–2106 CLOSED — **out of scope** for this change (do not reopen).

## Decision

Queue FEATs **2501→2506** on `main` AutoAgents drain. Prefer amend-in-place of intent_route / retrieve / panel over parallel duplicate modules.

## Non-goals

VEMA live transport, TTS, streaming chat history, extra models, lowering tool confidence thresholds.
