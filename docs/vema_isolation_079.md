# VEGA 0.0.79 — VEMA isolation and safe routing

## Incident (Open Safari → Maestro threads)

On 2026-12-13 ~17:27–17:29 local, three Agent Local turns recorded
`kind=general`, `query_len=11` (matches `Open Safari`), each calling
`maestro_work` against live VEMA:

| Local time | PID | agent_session_id | client_request_id | maestro_request_id | session_ref |
|---|---|---|---|---|---|
| 17:27:26 | 23400 | 806210cc-… | 92c9f398… | 32b2c689… | vs_1fac9e50908dfa92 |
| 17:27:44 | 23690 | 1d40c68e-… | 038d652f… | 6a6793a6… | vs_9285a52c7165e117 |
| 17:28:56 | 24443 | c674e813-… | 9459b4df… | c3844f3d… | vs_2ddbf31f826a72fc |

Attribution: **live Agent Local orchestration** on the LLM path after Laya
rejected `unsupported_app` and routed to `llm`. Not three duplicates inside one
turn — three independent interactions. AutoAgents GUI tests were not proven as
the submitter from logs alone; the backend that executed VEMA was Agent Local
(`qwen3.5:9b`). Do **not** auto-delete those Maestro threads.

## Fixes

1. `context/vema_egress.py` — fail-closed live HTTP in test mode.
2. `context/local_capability.py` — unsupported local opens never become work.
3. Host duplicate `maestro_work` suppression (Pydantic AI turn).
4. Request-state wording + eval assertion fixes.

## Opt-in live VEMA

```bash
VEGA_ALLOW_LIVE_VEMA=1
```

Routine tests must use stub/mocks. Even “read-only” work can create threads.
