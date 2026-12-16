# Phase 2B.1.1 — Minimal Core correctness review (offline)

Branch: `vega/v1-phase2b-harness`  
Prior Core: `ae6535b`  
Baseline preserved: `vega-v1-baseline-memory-1`  
Live inference: **no**. TTS execution: **no**. Production integration: **no**.

## Correctness fixes

1. **Authorization** — `execute_allowed` defaults False; host-only gate; ambient/model never grant it.
2. **Second inference** — response-only schema; actions rejected; ops dispatched at most once.
3. **Speech + action** — optional `ack` then verified `final` via `on_event` (no extra agent loop).
4. **Preview / failed ops** — no unverified success publish/history; structured failure info.
5. **Cancellation** — rechecked after provider, before dispatch/publish/commit.
6. **Ollama client** — top-level `think=false`; `options.temperature/num_ctx/num_predict`; measured_usage.
7. **Memory / compaction** — injectable clocks; turn markers; full budget inputs; oversized request fail-closed.

## Offline tests

```
tests_run: 37
failures: 0
errors: 0
ok: True
```

Includes prior coverage plus regression for all findings above.
UAT 14+9 replay uses **fixture JSON** (not model success). Both fixture files ship in the outbound ZIP.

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

### Experimental core (non-blank LOC) + net vs ae6535b

```
validate.py            103    (net -4)
memory.py              155    (net +34)
assemble.py            158    (net +25)
operations.py          39     (net -11)
dispatch.py            69     (net +7)
core.py                468    (net +256)
ollama_client.py       82     (net +37)
prompts/system.txt     33
schema JSON lines      49
TOTAL core files       1156
core py net vs 2B.1    +344
```

### Baseline reference files (product, for scale only)

```
pydantic_ai_backend.py       1955
conversation_session.py      442
prompts/pydantic_ai.md       38
```

## Trade-offs (no hardcoded winner)

### Experimental strengths
- Host-owned execute_allowed (default False); model never grants execution
- Response-only second inference; no double dispatch
- Ack/final/failure event surface for MQ/TTS without a second agent loop
- Denied/failed ops never publish or store unverified success speech
- Cancel checks after provider, before dispatch/publish/history commit
- Ollama payload: top-level think=false + num_ctx/num_predict options
- Injectable clocks + TemporalBufferAdapter; plain-content compaction

### Experimental risks / limitations
- No live model validation — semantic quality unknown
- Whether to propose actions still depends on model + prompt
- Only one local operation implemented
- Ack/final events are callbacks only (not wired to product MQ/TTS)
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
- Action **proposal** quality still depends on the model (host only gates execution).
- Multi-action dependency chaining not implemented.
- `on_event` is not wired to product MQ/TTS yet.
- No GUI / Maestro / production integration.

## Deliverables map

- Source: this directory
- UAT fixtures: `../fixtures/uat_14_turns.json`, `../fixtures/uat_9_turns.json`
- Example Ollama payload: `out/example_ollama_payload.json`
- Offline summary: `out/offline_test_summary.json`
- Architecture (incl. auth boundary): `ARCHITECTURE.md`

Wait for review before live testing or integration.
