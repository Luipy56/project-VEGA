# VEGA 0.0.83 — daily component logs

```text
logs/
  2026-12-13/
    app.jsonl
    ui.jsonl
    voice.jsonl
    routing.jsonl
    agent.jsonl
    vema.jsonl
    launcher.log
    listener.log
  tests/<run_id>/...
```

Legacy `logs/vega.log` remains on disk. New events write only to the dated tree.

## Export last 30 minutes (agent + VEMA)

```bash
python scripts/collect_logs.py --last 30m --components agent,vema --output vega-diagnostics.zip
```

No network. Output is sanitized (tokens/prompts redacted).

## Config (env)

- `VEGA_LOG_DIR` — root (tests set this)
- `VEGA_LOG_MAX_BYTES` — default 10 MiB
- `VEGA_LOG_KEEP` — rotated segments per file (default 32)
- `VEGA_LOG_RETENTION_DAYS` — default 14
- `VEGA_LOG_DIR_MAX_BYTES` — default 500 MiB
- `VEGA_TEST_MODE=1` — isolate under `logs/tests/<run_id>/` unless `VEGA_LOG_DIR` is set
- `VEGA_LOG_TRANSCRIPTS=1` — opt-in full transcript fields
