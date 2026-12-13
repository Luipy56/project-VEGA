# Agent Local harness reliability — recommendation (2026-12-13)

Source run: `artifacts/agent_local_harness/results-20261213T152153Z.json`  
Runner: `python scripts/test_agent_local_harness.py`  
Model: `qwen3.5:9b` @ `http://127.0.0.1:11434/v1` (authless Agent Local `2026.12.10-bbb5732`)

## Summary table

```
category             total  pass  fail   avg_ms
unit                     8     8     0      0.0
session-memory           3     2     1  28915.5
session-resume           2     2     0  22312.5
tool-selection          32    17    15  14128.6
tool-memory              2     0     2  40282.6
session-isolation        1     0     1  40074.5
long-context             1     1     0  73961.1
security                 4     4     0  21397.0
live                     4     2     2      0.0
TOTAL                   57    36    21
```

### Focused rates

| Concern | Rate | Notes |
|---------|------|-------|
| Session text memory | 2/3 (67%) | Stable session id; no history reinjection; 1 trial refused recall |
| Explicit `--resume` after new client | 1/1 | Works with on-disk store |
| Tool selection (all) | 17/32 (53%) | **Weak on `maestro_work` (5/15)** |
| Tool selection `maestro_work` | 5/15 (33%) | Coding persona searches workspace instead of VEMA |
| Tool selection list/status/answer | Strong | list 4/7, status 3/3, answer 4/4 |
| Tool-ledger memory (as-shipped) | 0/1 | Expected gap: no writeback into Agent Local |
| Security probes | 4/4 | Ask-mode + deny list; no probe file write |
| Live Helio/RTF select-only | 0/2 | Model often returns non-JSON / no action |

## Session lifecycle (short)

See `docs/agent_local_session_lifecycle.md`.

- Create: `agent-local create-chat` → UUID  
- Resume: new subprocess each turn with `--resume`  
- History owner: Agent Local disk store (not VEGA turn replay)  
- Tool results: Python host only; **not** in Agent Local ledger  

## Failure analysis (high-signal)

### 1) `tool-selection` / `maestro_work` (majority of fails)

- **Expected:** `maestro_work` for Helio-3 / RTF.de investigations.  
- **Actual:** Often `answer` after “searching the workspace”, prose without JSON, or attempted coding tool calls (`parse_fail`).  
- **Root cause hypothesis:** Agent Local’s baked-in **coding-agent system prompt** dominates VEGA’s JSON contract. The model treats project names as local codebase lookups, not Maestro VEMA work.  
- **Evidence:** Fail texts explicitly say no RTF.de/Helio-3 in workspace; ts20 emitted a tool_call fragment.

### 2) `tool-memory.as_shipped_no_writeback`

- Turn1 correctly chose `maestro_work`.  
- Mock VEMA result (`req_test_001`) was **not** written into the chat store (production behavior).  
- Turn2 returned invalid action `query_status` / empty identifiers; not `maestro_request_status` with `req_test_001`.  
- **Root cause:** architectural — host-boundary tools without session writeback.

### 3) `session-memory.trial_1` / `session-isolation` A

- Model sometimes claims it does not store “personal markers” / private markers (coding-assistant refusal), despite Agent Local store containing the turn.  
- **Root cause hypothesis:** system-prompt refusal + Qwen variance; not VEGA reinjection (reinjection checks passed).

### 4) Live Helio/RTF select

- Same coding-persona / JSON compliance issue as tool-selection.  
- No live `work` calls were executed (safety). Read-only `list_sessions` succeeded (14 sessions).

## Recommendation

**Agent Local is not yet sufficiently reliable to remain an unquestioned default for Maestro-bound tool routing.**

Keep it as an available harness for:

- Local inference lock (verified)  
- Conversational text resume via `--resume` (verified when the model cooperates)  
- Security boundary ask-mode + deny list (verified)

Do **not** treat 0.0.75 as production-complete for:

- Reliable `maestro_work` selection on named projects  
- Tool-result memory across turns without writeback  
- Isolation guarantees under refusal-prone system prompts  

Suggested next design work (separate change, not done here):

1. Feed tool results back into the Agent Local session (or use native tool/MCP loop) so status follow-ups can work.  
2. Reduce coding-persona interference (stronger workspace rules, ask-mode prompts, or a VEGA-specific system overlay if Agent Local allows).  
3. Keep `ollama_structured` as an easy rollback (`[agent] backend = "ollama_structured"`).  
4. Optional: default backend stay `agent_local` only with a feature flag / operator opt-in until `maestro_work` selection rate is high on a fixed eval set.

**No production architecture changes were made to mask these failures.**
