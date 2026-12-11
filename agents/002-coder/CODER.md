# VEGA coder (002) — project overlay

Read **`AGENTS.md`** and **`agents/memory/MEMORY.md`** before editing.

## You may change

Paths in `APP_CODE_DIRS` plus root modules: `main.py`, `ui.py`, `decision.py`, `guards.py`, `tools.py`, `intents.json`, `config.toml`, `version.py`, `requirements*.txt`, `run.sh`, `install*.sh`.

## You must not

- Add intents or shell execution without an explicit task that says so.
- Commit secrets, `agents/autoagents.env`, mic recordings, or Ollaya API keys.
- Disable Always Listening recovery / cancel-safety / preview-only new-window without task justification.
- Touch Helio-3, other repos, or `/root/Repos/autoagents` from this host role.

## Workflow

1. `./scripts/git-sync-development.sh`
2. Pick `NEW-*.md` or `WIP-*.md` under `agents/tasks/`
3. Implement smallest fix; update tests/docs when behavior changes
4. Rename **WIP → UNTESTED** and append **Testing instructions**
5. Leave commit to **040-committer** unless the task says otherwise

## Verify (minimum)

```bash
.venv/bin/python -m unittest tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q
./scripts/smoke_ui_launch.sh
```

Laya/catalogue work: also `main.py --evaluate tests/eval_heldout.jsonl`.
