# Project VEGA

Local **macOS** voice/command Pre-PoC: speech or text → **Ollaya (`laya:multilingual`)** → fixed Python tools (Chrome / Terminal / Finder / volume). UI is **pywebview** liquid glass.

Autonomous work runs through **`agents/`** (autoagents factory). Adapt with `agents/IFNEWMUST.md`. Upstream package: [Luipy56/autoagents](https://github.com/Luipy56/autoagents) — do not edit a separate clone for host-specific rules; mold **this** tree.

## Layout

| Path | Role |
|------|------|
| `main.py` / `ui.py` / `ui_assets/` | App entry + Liquid Glass UI |
| `decision.py` / `intents.json` / `guards.py` | Ollaya decide client, catalogue, lexical/new-window guards |
| `tools.py` | macOS actions (open apps, volume) |
| `listen/` | Always Listening (Apple Speech helper / Whisper+VAD) |
| `speech/` | Manual Whisper capture + workers |
| `native/VegaListener` | Swift SFSpeech helper + `.app` |
| `tests/` | Unit + eval JSONL (`eval_heldout`, `eval_intents`) |
| `docs/` | Validation, Laya notes, screenshots, **Phase 2 plan** (`phase2_temporal_context.md`) |
| `scripts/` | bump, smoke UI, `eval_laya`, git-sync, move-task-to-done |
| `agents/` | autoagents loop + task queue |
| `version.py` | Semver (`v0.0.x`); patch auto-bump |

## Run the app

```bash
cd ~/Repos/project-VEGA
./install.sh
./scripts/build-listener.sh   # when native helper changes
./scripts/smoke_ui_launch.sh
./run.sh
```

Optional Whisper: `./install-whisper.sh`. Ollaya must listen on `http://127.0.0.1:11435` with `laya:multilingual`.

## Run the agent loop

```bash
cd ~/Repos/project-VEGA
export PATH="$HOME/.local/bin:$PATH"
cp -n agents/autoagents.env.example agents/autoagents.env   # once; fill secrets locally
./agents/agent-loop.sh help
./agents/agent-loop.sh          # full cycle loop
```

Integration branch is **`main`** (see `agents/autoagents.env`).

## Agent rules (all roles)

1. **Stack:** Python 3.12+, pywebview, Ollaya HTTP API, optional MLX Whisper, Swift VegaListener. Prefer smallest change; do not invent new intents without operator ask.
2. **Safety:** Never lower execution guards casually. Preserve preview-only for `*_new_window`, lexical rejects, and `score_temperature` docs in `docs/laya_improvement.md`.
3. **Tests:** After decision/UI/listen changes run:
   - `.venv/bin/python -m unittest tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q`
   - `./scripts/smoke_ui_launch.sh`
   - When touching Laya catalogue: `.venv/bin/python main.py --evaluate tests/eval_heldout.jsonl` (and/or `scripts/eval_laya.py`)
4. **Logs:** `logs/vega.log`, `logs/vega-listener.log` (rotated). Do not commit secrets or raw mic audio.
5. **Git:** Sync with `./scripts/git-sync-development.sh` (honors `AGENT_INTEGRATION_BRANCH=main`). Committer must not push stamp-only empty loops (package fix in autoagents).
6. **Version:** `./scripts/bump_version.py` on material changes; identity **Luipy56** / `yoelberjaga@gmail.com` for commits.
7. **Memory:** Durable facts → `agents/memory/MEMORY.md` and task files; keep chat short.
8. **Do not** expand the intent catalogue until held-out Laya reliability stays high; quality before quantity.
9. **Redmine:** Product trail is issue **#8564** when notes are warranted (MaestroBot / operator).

## Phase 2 (partial)

`context/` TemporalBuffer (FEAT 0001) + Settings privacy (FEAT 0004) + retrieval (FEAT 0003) + Ollama client (FEAT 0005) + listen finals → buffer wire (FEAT 0002) + wake router (FEAT 0006) + e2e reminder path (FEAT 0007 / `docs/phase2_validation.md`) exist; Maestro **2C stub** path (schema/client/sanitize/router/Settings + e2e `docs/vema_validation.md`) is implemented off by default — live transport TBD. See `docs/phase2_temporal_context.md` / `docs/phase2_ollama.md` / `docs/vema_protocol.md`. Do not implement further Phase 2 slices from AGENTS.md alone — promote one FEAT at a time.

## Minimum good enough (factory)

- Always Listening + Dictation / Whisper paths launch without Cocoa abort (`smoke_ui_launch`).
- Supported commands on held-out eval stay high with **0** reject false accepts.
- Unit tests green for wake / guards / core.
