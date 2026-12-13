# VEGA 0.0.80 — Pydantic AI GUI acceptance

Opt-in only. Committed `[agent] backend` stays `agent_local`.

## How to run

```bash
VEGA_AGENT_BACKEND=pydantic_ai VEGA_VEMA_MOCK=1 VEGA_TEST_MODE=1 \
  bash scripts/run-gui-pydantic-acceptance.sh
```

LaunchAgent: `gui/$UID` so pywebview/AppKit run in Aqua. Mocks intercept VEMA.
Do not set `VEGA_ALLOW_LIVE_VEMA`.

## Run 2026-12-13 (homemac Aqua)

- Version 0.0.80, Aqua true, elapsed 23.6s
- Conversation id `01a27081-7bcf-7006-8d95-c083b8387340`
- Thermal: no warning
- Helio-3: `maestro_work` → `req_gui_001` / `vs_gui_001`
- Status used `req_gui_001`
- RTF.de: `req_gui_002` (separate)
- Return to Helio-3 reused `req_gui_001`
- Open Safari: unsupported local, 1.6ms, zero tools
- Session list: `maestro_list_sessions` (mock 2)
- One work call per Helio/RTF turn (no duplicate live dispatch)
- GUI score `ok: true`

Quirk: the first general question ("What is VEGA, in one sentence?") was treated as incomplete by Qwen. Follow-up memory still worked.

## Default backend

Do not switch production default yet. Rollback if ever switched: set `[agent] backend = "agent_local"` (current committed value) and unset `VEGA_AGENT_BACKEND`.
