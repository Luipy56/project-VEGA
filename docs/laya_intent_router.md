# Laya / LLM-first intent router (FEAT 1302; amends 2501 / 2401)

**Status:** Implemented. Top-level routes sit **around** the existing Laya tool catalogue — they do **not** replace it and do **not** lower Ollaya acceptance thresholds.

Authoritative pipeline after internal Extended Voice controls:

1. **Laya** — supported local macOS tools only (conservative thresholds)
2. **Qwen** — default for every other non-empty request (bounded orchestration)

There are **no** conversational / follow-up phrase allowlists deciding whether the LLM runs. Temporal retrieve heuristics remain inside orchestration for **packing**, not for routing.

## Routes

| Route | Meaning | Execution |
|-------|---------|-----------|
| `local_tool` | Laya accepted a catalogue macOS intent | Existing Preview/Execute tool pipeline |
| `llm` | Soft Laya miss (incl. negation, unsupported, unsafe shapes) | Bounded orchestration (`orchestrate_llm_query`, ≤3 structured Qwen calls + hybrid retrieve); **no tools** → Response Panel |
| `unknown` | Empty input only | No execution, no LLM call |

**VEMA / Maestro** stays a **separate** allowlist path after Laya miss (checked in `CommandService` before the LLM path; not folded into tool execution).

Deprecated labels `llm_general` / `llm_context` collapse to `llm` (aliases kept in code for imports).

## Flow

```text
internal Extended Voice controls (if any)
  → Laya /api/decide (thresholds unchanged)
       ├─ accepted → route=local_tool → tools / preview
       └─ rejected → route_request
              ├─ empty → unknown
              ├─ VEMA allowlist → sanitize → Maestro (separate)
              └─ llm → orchestrate_llm_query (≤3 structured calls + hybrid retrieve)
```

**Manual Run:** wake word optional (strip VEGA/JARVIS when present; otherwise route the full line).

**Always Listening:** still requires a wake word before dispatch; non-wake finals may fill the temporal buffer.

## Calibration approach

1. Keep Laya catalogue + `acceptance_threshold` / `score_temperature` as today.
2. Labelled ES/EN dataset (`tests/eval_laya_routes.jsonl`, ≥100 rows) with independent held-out (`tests/eval_laya_routes_heldout.jsonl`) using `local_tool` | `llm` (empty → `unknown` only in live code).
3. Post-reject routing is **LLM-first** (`context/intent_route.route_request`) — no phrase allowlists.
4. Offline harness: `scripts/eval_laya_routes.py` (no Ollaya/Ollama required).

## Diagnostics

`CommandOutcome` carries `route`, `route_confidence`, `route_reason`, plus optional orch diagnostics (`orch_iterations`, `orch_status`, `orch_phases`, `orch_context_chars`, `orch_estimated_tokens`). Liquid Glass Details JSON includes the same fields plus Response Panel source/phase — never private buffer/prompt text.

## Files

- `context/intent_route.py` — `route_request` (+ `classify_top_level_route` alias)
- `context/router.py` — context phrase helpers for packing + `answer_general_query` / `answer_context_query`
- `context/orchestrate.py` — bounded LLM loop (`on_phase` → panel progress)
- `main.py` — wake / Manual wiring (llm → orchestration)
- `ui.py` — Manual Run optional wake; Always Listening keeps wake gate
- `response_panel.py` — `llm` → Qwen source; Thinking / Retrieving / Finalizing phases
- `tests/eval_laya_routes.jsonl` / `tests/eval_laya_routes_heldout.jsonl`
- `tests/test_intent_route.py`
- `tests/test_response_panel.py`
