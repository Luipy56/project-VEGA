# VEGA Core Experimental — launch instructions

## Status (pre-launcher)

| Item | Status |
| --- | --- |
| Phase 2B.1.2 (named milestone) | Did **not** exist as a prior commit; 2B.1.1 Core correctness (`3b277d9`) was the prerequisite |
| Functional experimental launcher | **Now delivered** |

## What to open

Desktop:

```bash
"/Users/luipy/Desktop/VEGA Core Experimental.command"
```

Or terminal:

```bash
cd /Users/luipy/Repos/project-VEGA-v1-phase1-memory && ./scripts/launch_vega_core_experimental.sh
```

Do **not** use `VEGA.app` (prod 0.0.118) or `VEGA Phase1 Memory.command` (pydantic_ai / legacy harness) for this experiment.

## What it forces

- `VEGA_AGENT_BACKEND=vega_core` (no Pydantic AI inference path)
- Native Ollama `/api/chat` + JSON schema + `qwen3.5:9b`
- Existing GUI / wake / Laya / MQ (Phase 2A.1) / Qwen3-TTS Ref B
- Fail closed if Core package missing (alert; no silent legacy fallback)
- `VEGA_TTS_REF_B_STRICT=1` (no silent Apple say voice switch)
- Opt-in diagnostics under `logs/vega-core-experimental/core_diag/` (`VEGA_CORE_DIAG=1`)

## Startup verification

Printed and logged at launch: git commit, launcher name, harness, model/endpoint, prompt digest/chars, schema, context window, TTS engine/ref, execute default.

## Manual UAT only

Wait for the operator to launch. No automated live inference benchmarks in this GO.

Cancel and Clear remain the existing GUI controls (New Conversation / Clear context / Cancel).
