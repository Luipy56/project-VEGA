# Ship notes — VEGA 0.0.131

## What

Python-owned VEMA confirmation state machine. Confirm/Reject no longer depend on Qwen or Laya.

## Kept from 0.0.130

- `AuthorizedMaestroEgress` sole `/work` boundary
- Maestro `prefer=resume` + `resume_only`
- Preview never posts remote work

## Added

- `context/vema_confirmation.py` — phases: candidates → selected → bound → execute ticket
- Aqua Confirm / Reject controls + structured candidates
- Marker `awhdawd` fail-closed exact metadata lookup (never session_ref)
- MQ release on Rejected/no-audio (`wait_turn_drain` + skip speech waiter)
- Short English TTS summary (Qwen3-TTS Reference B); details in Aqua
- Fake-gateway tests: `tests/test_vema_confirmation_131.py`

## Do not

- Auto-pass human acceptance
- Live work-producing tests until authorization matrix passes
- MAVE / prompt modularization / Preview installs / new branches

## Rollback

See `docs/rollback-0.0.131.md` → tag `v0.0.130`.
