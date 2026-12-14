# Launch VEGA 0.0.103 RVC (integration worktree)

## Do NOT use Desktop / Applications VEGA.app

Those bundles point `ProjectRoot` at the dirty `main` checkout:

- `~/Desktop/VEGA.app` → `~/Repos/project-VEGA`
- `~/Applications/VEGA.app` → `~/Repos/project-VEGA`

## Correct launch (integration tree only)

```bash
cd ~/Repos/project-VEGA-wt-rvc-integrate
VEGA_TTS=1 VEGA_TTS_RVC=1 ./scripts/launch_rvc_integrate.sh
```

Or:

```bash
cd ~/Repos/project-VEGA-wt-rvc-integrate
VEGA_TTS=1 VEGA_TTS_RVC=1 ./run.sh
```

- Voice A baseline (`index_rate=0.5`, `protect=0.5`) is the default in `[tts_rvc]` (still `enabled=false` in git).
- Env activates RVC without writing config.
- Rollback: unset `VEGA_TTS_RVC` or set `VEGA_TTS_RVC=0` and restart.

## Branches

- `wt/rvc-integrate-103` — integration + Aqua launch shim (`update_ui_toml` minimal) + ES detect fix
- Dirty `main` checkout left untouched; shared `main` branch not advanced
