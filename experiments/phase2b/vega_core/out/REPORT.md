# Phase 2B.1 — Minimal VEGA Core Prototype (offline)

Branch: `vega/v1-phase2b-harness`  
Baseline preserved: `vega-v1-baseline-memory-1`  
Live inference: **no**. TTS execution: **no**. Production integration: **no**.

## What was built

Isolated harness at `experiments/phase2b/vega_core/`:

- Editable system prompt (GO verbatim)
- Formal JSON schema (`speech` / `display` / `actions`)
- Fail-closed validator + dispatch
- Conversation / ambient / ops memory separation
- Plain-content context assembly + compaction
- Read-only `system_status` operation (mock in offline tests; product collector optional)
- Ollama client stub for future live UAT (`format=schema`, `think=false`, `temperature=0`)

## Offline tests

```
tests_run: 24
failures: 0
errors: 0
ok: True
```

Covered: schema validation, speech/display/action/silent paths, ambient non-authorization,
UAT 14+9 replay with **fixture JSON** (not model success), compaction + ops ID survival,
cancellation, preview deny, growth curves.

Data classes are labelled in test outputs (`uat_replay_fixture`, `synthetic_growth`, etc.).

## Context growth (realistic budget 32768)

```
N    hist_msgs  plain_chars  est_tokens  ops_ids
10   20         520          130        0
25   50         1315         328        1
50   100        2640         660        2
100  200        5290         1322       4
```

Stress (artificially reduced budget — labelled): compact_events=18, hist=8, ops=['req_stress']

## LOC / complexity

### Experimental core (non-blank LOC)

```
validate.py            89
memory.py              98
assemble.py            114
operations.py          40
dispatch.py            53
core.py                190
ollama_client.py       42
prompts/system.txt     33
schema JSON lines      32
TOTAL core files       691
```

### Baseline reference files (product, for scale only)

```
pydantic_ai_backend.py       1955
conversation_session.py      442
prompts/pydantic_ai.md       38
```

## Dependency comparison

| | Baseline product path | VEGA Core experiment |
| --- | --- | --- |
| Agent framework | Pydantic AI | None |
| Structured output | Tool-calling agent | Ollama `format=schema` |
| Harness deps | pydantic-ai + providers | Python stdlib |
| Local ops | Multiple Mac tools + keyword preflight | `system_status` via schema only |
| Maestro | Client present (optional) | Postponed |

## Trade-offs (no hardcoded winner)

### Experimental strengths
- Single JSON contract; fail-closed validation; no raw JSON to TTS
- Plain-content compaction (no object-repr inflation)
- Clear conversation / ambient / ops separation
- Stdlib-only harness; native Ollama structured output path ready
- No keyword Mac forcing; actions only via validated schema

### Experimental risks / limitations
- No live model validation in this phase — semantic quality unknown
- Second inference after ops not exercised with a real model
- Only one local operation implemented
- Streaming / progressive speech not implemented
- Maestro / full ops framework postponed

### Baseline strengths
- Proven tool loop, Hooks ambient injection, MQ/TTS integration
- Manual UAT 9/9 on baseline memory tag
- Rich tool surface already wired for Maestro later

### Baseline risks
- Compaction estimator inflation (Phase 2A.1 audit)
- Larger instruction + agent framework surface
- Keyword Mac preflight still exists in product path (not in Core)

## Remaining limitations

- Semantic quality of qwen3.5:9b with this prompt/schema is **unproven** (no live calls).
- Multi-action dependency chaining not implemented (only independent sequential dispatch).
- No GUI/MQ/TTS wiring in the experiment.
- No Maestro operations.

## Deliverables map

- Source: this directory
- Example Ollama payload: `out/example_ollama_payload.json`
- Offline summary: `out/offline_test_summary.json`
- Architecture: `ARCHITECTURE.md`
- Integration/UAT proposal: `INTEGRATION.md`

Wait for review before live testing or integration.
