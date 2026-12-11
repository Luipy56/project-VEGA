# VEMA (Phase 2C) — Validation checklist

Short automated + manual gates for the stub handoff path
(wake → sanitize → `StubMaestroClient` task id in UI result text).
Preserve Always Listening and Laya tool-first routing.

**Live Maestro transport** (HTTP / Discord / file drop) is a **later FEAT** after
VEMA transport decisions — do **not** block this checklist on a real Maestro
endpoint. See `docs/vema_protocol.md` open decisions.

## Automated (required)

```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_vema_e2e -q
.venv/bin/python -m unittest \
  tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q
./scripts/smoke_ui_launch.sh
```

Optional VEMA unit regression:

```bash
.venv/bin/python -m unittest \
  tests.test_vema_router tests.test_vema_sanitize tests.test_maestro_client \
  tests.test_vema_settings -q
```

**PASS rules for `tests.test_vema_e2e`:**

- Mocked Ollama returns JSON `{title, prompt}`; `StubMaestroClient` assigns `stub-…`.
- `CommandService` / router result text includes the task id and sanitized title.
- Stored stub payload `prompt` matches sanitized text — **not** raw STT / secretish wake dump.
- Default `[vema] enabled = false` refuses without calling Ollama; tools stay first (`abre Chrome`).

## Manual (optional — stub only)

Prereqs: Always Listening working; Settings → **Maestro (VEMA)** available;
optional local Ollama on `127.0.0.1:11434` with a sanitize model if you want a
live LLM (otherwise leave VEMA off except for this check).

1. Confirm `config.toml` `[vema] enabled = false`, `transport = "stub"` by default.
2. Settings → Maestro (VEMA): enable + leave dry-run off (or on for dry-run wording).
3. Wake (EN): **“VEGA, ask Maestro to note Phase 2C stub status”** (or ES:
   **“VEGA, dile a Maestro que revise Redmine”**).
4. Result panel shows `Completed` / short text like
   `Queued Maestro task stub-…: …` (or `Dry-run Maestro task stub-…` when dry-run).
5. Disable VEMA in Settings → same wake should Reject with a clear disabled reason.
6. Tool sanity: **“VEGA, abre Chrome”** still Preview/Executes on the Laya path
   (no Maestro enqueue).

## Out of scope / do not block on

- Live Maestro transport or auth to lu-zero
- Choosing a permanent sanitize model winner
- TTS of the queued-task confirmation
- Changing wake-word rules or Laya catalogue intents
