# Laya binary intent router (FEAT 2501; amends 2401)

**Status:** Implemented. Top-level routes sit **around** the existing Laya tool catalogue — they do **not** replace it and do **not** lower Ollaya acceptance thresholds.

Laya only decides: **authorized local tool** vs **delegate to LLM** (plus safe `unknown`). It does **not** classify general vs context vs chat; temporal retrieve belongs to VEGA orchestration (FEAT 2502+).

## Routes

| Route | Meaning | Execution |
|-------|---------|-----------|
| `local_tool` | Laya accepted a catalogue macOS intent | Existing Preview/Execute tool pipeline |
| `llm` | Tool miss + conversational / knowledge / reminder phrasing | Bounded orchestration (`orchestrate_llm_query`, ≤3 structured Qwen calls + hybrid retrieve); no tools → Response Panel |
| `unknown` | Negation, unsupported app, unsafe, ambiguous | No execution, no LLM side effects |

**VEMA / Maestro** stays a **separate** allowlist path after Laya miss (not folded into the three as “executed”).

Deprecated labels `llm_general` / `llm_context` collapse to `llm` (aliases kept in code for imports).

## Flow

```text
wake text
  → Laya /api/decide (thresholds unchanged)
       ├─ accepted → route=local_tool → tools / preview
       └─ rejected → classify_top_level_route (heuristics)
              ├─ VEMA allowlist → sanitize → stub Maestro (separate)
              ├─ llm → orchestrate_llm_query (≤3 structured calls + hybrid retrieve)
              └─ unknown → Rejected
```

## Calibration approach

1. Keep Laya catalogue + `acceptance_threshold` / `score_temperature` as today.
2. Labelled ES/EN dataset (`tests/eval_laya_routes.jsonl`, ≥100 rows) with independent held-out (`tests/eval_laya_routes_heldout.jsonl`) using `local_tool` | `llm` | `unknown`.
3. Post-reject routing is **criteria / lexical heuristics** (`context/intent_route.py`), not ONNX fine-tuning.
4. Adding examples to the route dataset ≠ fine-tuning Laya weights.
5. Offline harness: `scripts/eval_laya_routes.py` (no Ollaya/Ollama required).

## Diagnostics

`CommandOutcome` carries `route`, `route_confidence`, `route_reason`, plus optional orch diagnostics (`orch_iterations`, `orch_status`, `orch_phases`, `orch_context_chars`, `orch_estimated_tokens`). Liquid Glass Details JSON includes the same fields plus Response Panel source/phase — never private buffer/prompt text.

## Files

- `context/intent_route.py` — route enum + classifier
- `context/router.py` — context phrase helpers + `answer_general_query` / `answer_context_query`
- `context/orchestrate.py` — bounded LLM loop (`on_phase` → panel progress)
- `main.py` — wake wiring (binary llm → orchestration)
- `response_panel.py` — `llm` → Qwen source; Thinking / Retrieving / Finalizing phases
- `tests/eval_laya_routes.jsonl` / `tests/eval_laya_routes_heldout.jsonl`
- `tests/test_intent_route.py`
- `tests/test_response_panel.py`
