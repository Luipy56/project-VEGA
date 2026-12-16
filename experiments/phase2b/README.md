# Phase 2B.0 — Offline harness A/B

Isolated experiment. No product integration.

- **A** (`harness_a.py`): simulates current Pydantic AI path (cleaned history, request-only ambient, inflated compaction estimate).
- **B** (`harness_b.py`): stdlib-only history + AmbientBuffer + OperationalState (RequestLedger/MaestroSessionCache shaped).

```bash
python3 experiments/phase2b/build_fixtures.py
python3 experiments/phase2b/run_compare.py
```

Outputs under `out/`. Baseline tag `vega-v1-baseline-memory-1` remains untouched.
