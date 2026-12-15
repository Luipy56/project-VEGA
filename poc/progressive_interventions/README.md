# PoC: Progressive Agent Interventions (patch line, not a branch)

Isolated harness under the active VEGA patch tree (`wt/corrective-107-ux`).  
Does **not** modify `VEGA.app` or production speech wiring.

## Run

```bash
cd ~/Repos/project-VEGA-wt-107-ux
.venv/bin/python -m poc.progressive_interventions.run --scenario all --speech mock
# optional real TTS (Reference B), still isolated from the app:
.venv/bin/python -m poc.progressive_interventions.run --scenario B --speech qwen3
```

Outputs under `poc/progressive_interventions/out/`.

## Question

Can one `run_stream_events()` pass emit an early useful intervention and a later complete answer without a second LLM call?
