# A0 / A1 / B comparison report (bounded)

Generated: 2026-12-13T15:47:13Z
Baseline 57-case suite retained (not overwritten).

## Resource notes
- Sequential backends; one inference at a time.
- Thermal: `pmset -g therm` reported no thermal/performance warning during runs.
- Full 57-case suite not re-run (Mac thermal caution from prior eval).

## Focused results

```
variant  pass fail skip   med_ms   p95_ms
A1          6    3    0   3440.3  20124.0
A0          6    3    0   4661.5  13882.4
B           6    4    0   5841.7  12089.5
```

### maestro_work subset (5 project-investigation prompts)
- **A1**: 4/5
- **A0**: 4/5
- **B**: 1/5

### Tool-result memory
- **A0/A1**: fail as-shipped (no writeback into Agent Local).
- **B (Pydantic AI)**: **PASS** — follow-up called `maestro_request_status` with `req_test_001`.

### Session text memory (B)
- **PASS** marker recall via Pydantic AI message history.

## Recommendation

Winner depends on priority:

- **Tool-result memory / multi-turn tool continuity:** **B (Pydantic AI)**.
- **Named-project `maestro_work` routing (this bounded set):** **A0/A1 (Agent Local)** ahead of B (B often chose list/status or clarified on held-out names).
- **Prompt-only uplift:** A1 reduces workspace-search language vs A0; overall pass counts similar on this small set — adopt A1 for clearer VEGA identity.

### Production stance
1. Keep default backend `agent_local` (do **not** auto-promote `pydantic_ai`).
2. Set `[agent_local] prompt_variant = "a1"` (A0 retained as `agent_local_a0.md`).
3. Keep `pydantic_ai` experimental until held-out `maestro_work` routing improves.
4. Rollback: `backend = "ollama_structured"` or `prompt_variant = "a0"`.

## Known limitations
- Agent Local still lacks tool-result writeback.
- Pydantic AI still sometimes picks list_sessions for unfamiliar project names.
- Bounded eval only; not a claim of universal reliability.
