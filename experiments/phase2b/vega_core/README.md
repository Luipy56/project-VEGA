# VEGA Core (Phase 2B.1) — Minimal experimental harness

Isolated prototype under `experiments/phase2b/vega_core/`.

**Not** production-integrated. Baseline tag `vega-v1-baseline-memory-1` untouched.

## Stack

- Python stdlib only (harness)
- Intended live path: Ollama `/api/chat` + `format=<JSON schema>` + `think=false` + `temperature=0`
- Offline phase: **no live inference**, **no TTS**

## Layout

| Path | Role |
| --- | --- |
| `prompts/system.txt` | Editable system prompt (GO verbatim) |
| `schema/response.schema.json` | Formal structured output contract |
| `validate.py` | Fail-closed JSON validation + routing |
| `memory.py` | Conversation / ambient / ops separation |
| `assemble.py` | Context assembly + plain-content compaction |
| `operations.py` | Trusted `system_status` |
| `dispatch.py` | Authorize/execute validated actions |
| `core.py` | Turn orchestrator |
| `ollama_client.py` | Future live client (unused offline) |
| `run_offline_tests.py` | Offline suite |

## Run offline tests

```bash
cd experiments/phase2b/vega_core
python3 run_offline_tests.py
```

## Manual UAT (later — wait for review)

1. Start Ollama with `qwen3.5:9b`.
2. Wire `ollama_client.chat` as provider (not done in this phase).
3. Use Phase1 Memory launcher only after explicit integration GO.
