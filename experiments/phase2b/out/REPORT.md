# Phase 2B.0 — Offline harness architecture comparison

Baseline: `vega-v1-baseline-memory-1` @ `cd5ed4e5bf814051363452d13de3d9247d8b4f3e`

## Data classes

- UAT user/assistant turns: **measured** from `phase1-acceptance` logs.
- Ambient + Maestro ops injects: **simulated fixtures**.
- Outgoing payloads: **simulated normalized** (no live provider calls).
- Provider token usage: **unavailable** (offline).

Note: No SessionBindingStore class in tree; operational state today is RequestLedger + MaestroSessionCache. Harness B mirrors those.

## UAT replay summary

### 14-turn session (`phase1-20261216-185620`)

```
metric                         A            B
turns                          14           14          
final_plain_chars              8257         8257        
final_est_tokens               3621         3621        
mean_plain_chars               7311.0       7311.0      
system_chars_resent            462          462         
ambient_in_history             0            0           
ambient_request_only           14           14          
history_messages_final         28           28          
ops_ids_preserved              True         True        
compaction_events              0            0           
```

### 9-turn session (`phase1-20261216-194134`)

```
metric                         A            B
turns                          9            9           
final_plain_chars              7365         7365        
final_est_tokens               3398         3398        
mean_plain_chars               6867.2       6867.2      
system_chars_resent            297          297         
ambient_in_history             0            0           
ambient_request_only           9            9           
history_messages_final         18           18          
ops_ids_preserved              True         True        
compaction_events              0            0           
```

## Context growth (simulated synthetic turns)

```
N     A_tok   B_tok   A_hist  B_hist  A_comp  B_comp  A_ops  B_ops
10    3348    3330    18      20      1       0       0      0     
25    3353    3589    18      50      16      0       1      1     
50    3353    4020    18      100     41      0       3      3     
100   3353    3542    18      44      91      1       6      6     
```

## Comparison axes

| Axis | A (Pydantic AI sim) | B (minimal stdlib) |
| --- | --- | --- |
| History model | cleaned Conversation msgs | plain role/content list |
| Ambient | request-only transient (Phase 2A) | request-only + AmbientBuffer |
| Compaction trigger | inflated `str(message)` style | plain content budget |
| Ops IDs | RequestLedger (parallel) | OperationalState (explicit, not in chat) |
| System prompt | resent each turn | resent each turn (parity) |
| Tool schemas | counted every turn | counted every turn (parity) |
| Extra deps | pydantic-ai stack | none for harness core |

## Features lost if Pydantic AI removed

- Agent tool registration / schema generation / RunContext deps
- Hooks(before_model_request) native request-only injection
- Conversation object + message_history / streaming APIs
- TestModel and pydantic-ai usage limits helpers
- Built-in part types (ToolCall/ToolReturn) pairing for compact
- Provider adapters (OllamaModel / OpenAIChatModel) already wired
- end_strategy / retries agent loop for multi-tool turns

## Recommendation

**HYBRID_EVOLVE**

Keep Pydantic AI for tools/streaming/Hooks. Fix compaction to use plain content (B's approach) and keep operational IDs in RequestLedger/MaestroSessionCache — not in chat. A full rewrite is not justified by UAT payload deltas alone.

Mean UAT final token delta (A−B, estimated): 0.0

## Effective payload example (UAT14 turn 3, truncated)

See `out/payload_examples.json` for full normalized dumps.

- A plain_chars≈6625, est_tokens≈3213
- B plain_chars≈6625, est_tokens≈3213

## Complexity

- A product surface: pydantic_ai_backend + conversation_session + Hooks (~large).
- B experiment core: ~200 LOC stdlib history/ops/ambient/compact.

No live inference. No product integration. Baseline tag untouched.

