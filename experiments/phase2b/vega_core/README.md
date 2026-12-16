# VEGA Core (Phase 2B.1.1) — Minimal experimental harness

Isolated prototype under `experiments/phase2b/vega_core/`.

**Not** production-integrated. Baseline tag `vega-v1-baseline-memory-1` untouched.

## Stack

- Python stdlib only (harness)
- Intended live path: Ollama `/api/chat` + `format=<JSON schema>` + top-level `think=false` + `options.temperature=0` + `num_ctx` / `num_predict`
- Offline phase: **no live inference**, **no TTS**

## Layout

| Path | Role |
| --- | --- |
| `prompts/system.txt` | Editable system prompt |
| `schema/response.schema.json` | Propose-round contract |
| `schema/response_only.schema.json` | Post-operation speech/display only |
| `validate.py` | Fail-closed JSON validation + routing |
| `memory.py` | Conversation / ambient / ops + injectable clock |
| `assemble.py` | Context assembly + plain-content compaction |
| `operations.py` | Trusted `system_status` |
| `dispatch.py` | Host-authorized execute (default deny) |
| `core.py` | Turn orchestrator (ack/final/failure events) |
| `ollama_client.py` | Native payload + mocked-HTTP tests |
| `run_offline_tests.py` | Offline suite |
| `ARCHITECTURE.md` | Auth boundary + memory model |

## Authorization (short)

- `execute_allowed` defaults **False** (Preview).
- Only trusted host state may set it True.
- Ambient and model JSON never grant execution.
- See `ARCHITECTURE.md` for deterministic vs model-dependent rows.

## Run offline tests

```bash
cd experiments/phase2b/vega_core
python3 run_offline_tests.py
python3 write_report.py
```

UAT fixtures live in `../fixtures/` (`uat_14_turns.json`, `uat_9_turns.json`).

## Manual UAT (later — wait for review)

1. Start Ollama with `qwen3.5:9b`.
2. Wire `ollama_client.chat` as provider (not done in this phase).
3. Use Phase1 Memory launcher only after explicit integration GO.
