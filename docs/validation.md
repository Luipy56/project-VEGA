# VEGA Always Listening — Validation

## Automated

```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_recovery tests.test_ui_launch_order tests.test_wake tests.test_core -q
./scripts/smoke_ui_launch.sh
```

## Logs

```bash
# Follow app + listener diagnostics
tail -f logs/vega.log logs/vega-listener.log

# Optional: include transcript lengths already; full text only if:
export VEGA_LOG_TRANSCRIPTS=1
```

Menu bar → **Open Logs** reveals `logs/`.

## Manual checklist (operator)

1. Launch `./run.sh`, enable Always (main switch).
2. Speak without wake word → UI shows Heard text; Always stays ON.
3. Stay silent 30s → helper may restart; Always stays ON; phase returns to listening.
4. `VEGA, abre Chrome` (Execute on/off as desired).
5. Unfocus window 2 minutes; confirm still listening.
6. Toggle Always off during a recovery delay → must stay off (no zombie recovery).
7. Quit via window close → process exits; no orphan `vega-listener`.

## Long soak (preferred ≥20 min)

Record from logs:

- `listener.restart_requested` count
- `listener.recognition_cancelled` with `intentional=true` vs unexpected
- `listener.recovery_succeeded` / `listener.recovery_exhausted`
- duplicate command dispatches (should be 0 thanks to wake cooldown)

Do not fabricate soak results. Paste real `logs/` excerpts into the Redmine note when done.
