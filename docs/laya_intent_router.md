# Laya lightweight intent router (FEAT 2401)

**Status:** Implemented (v0.0.37). Top-level routes sit **around** the existing Laya tool catalogue — they do **not** replace it and do **not** lower Ollaya acceptance thresholds.

## Routes

| Route | Meaning | Execution |
|-------|---------|-----------|
| `local_tool` | Laya accepted a catalogue macOS intent | Existing Preview/Execute tool pipeline |
| `llm_general` | General Q&A / explanations / small-talk after a tool miss | Qwen (`think=false`), no tools → Response Panel |
| `llm_context` | Temporal reminder allowlist | Retrieve buffer cluster + Qwen → Response Panel |
| `unknown` | Negation, unsupported app, unsafe, ambiguous | No execution, no LLM side effects |

**VEMA / Maestro** stays a **separate** allowlist path after Laya miss (not folded into the four as “executed”).

## Flow

```text
wake text
  → Laya /api/decide (thresholds unchanged)
       ├─ accepted → route=local_tool → tools / preview
       └─ rejected → classify_top_level_route (heuristics)
              ├─ llm_context → answer_context_query
              ├─ VEMA allowlist → sanitize → stub Maestro (separate)
              ├─ llm_general → answer_general_query (Qwen)
              └─ unknown → Rejected
```

## Calibration approach

1. Keep Laya catalogue + `acceptance_threshold` / `score_temperature` as today.
2. Labelled ES/EN dataset (`tests/eval_laya_routes.jsonl`, ≥100 rows) with independent held-out (`tests/eval_laya_routes_heldout.jsonl`).
3. Post-reject routing is **criteria / lexical heuristics** (`context/intent_route.py`), not ONNX fine-tuning.
4. Adding examples to the route dataset ≠ fine-tuning Laya weights.
5. Offline harness: `scripts/eval_laya_routes.py` (no Ollaya/Ollama required).

## Diagnostics

`CommandOutcome` carries `route`, `route_confidence`, `route_reason`. Liquid Glass Details JSON includes the same fields plus Response Panel source/phase.

## Files

- `context/intent_route.py` — route enum + classifier
- `context/router.py` — expanded context phrases + `answer_general_query`
- `main.py` — wake wiring
- `response_panel.py` — `llm_general` → Qwen source
- `tests/eval_laya_routes.jsonl` / `tests/eval_laya_routes_heldout.jsonl`
- `tests/test_intent_route.py`
