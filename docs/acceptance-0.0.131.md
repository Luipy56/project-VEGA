# VEGA 0.0.131 human acceptance

Do not auto-pass. Leave remote work-producing live tests disabled until this checklist passes on fake-gateway / unit evidence first.

Primary goal: VEMA confirmation is deterministic, safe, and independent of LLM behavior.

## Preconditions

- Canonical `main` at tag `v0.0.131`
- 0.0.130 `AuthorizedMaestroEgress` + Maestro `resume_only` intact
- No Preview app install; no new branches/worktrees; no MAVE; no prompt modularization

## Authorization matrix (must pass before any live `/work`)

1. Preview + resolve: candidates may appear; zero `/work` POSTs
2. Execute without Confirm: no remote work
3. Confirm without Execute: binds session only; zero `/work`
4. Confirm + Execute: `/work` with `prefer=resume` + `resume_only` to the exact confirmed `vs_*` ref
5. Reject: clears pending; zero `/work`; MQ free for next turn
6. Operator marker `awhdawd`: never used as `session_ref`; unresolved marker fails closed
7. Invalid / unbound ref: rejected; no smart create
8. Model `session_ref` / fabricated ACK cannot authorize execute
9. Ordinary Qwen chat while pending: pending preserved; no false Maestro ACK
10. Repeated Confirm with no pending: rejected safely
11. Rejected turn with no audio (`UnexpectedModelBehavior`): MQ releases; next turn starts
12. Aqua shows structured candidates + Confirm/Reject controls
13. TTS speaks short English summary only (not full candidate dump)
14. Rollback: work stays fail-closed via AuthorizedMaestroEgress (no unsafe bypass)

## Evidence

Unit: `tests.test_vema_confirmation_131`, `tests.test_vema_authorized_egress_130`
Logs: `vema.authz.*`, `mq.speech_finished` with `skipped_for_state=Rejected`, `tts.lifecycle`

## Human sign-off

- [ ] Matrix items 1–14 observed
- [ ] Operator initials / date
- [ ] Pass / Fail (circle one)
