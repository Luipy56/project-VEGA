# VEGA 0.0.130 human acceptance

Do not auto-pass. Leave remote work disabled until this checklist passes.

Effective flags: Settings / `load_config` merge (`safe_session_continuity`). Default ship keeps work locked when continuity is off.

## Matrix

1. Flag OFF: all VEMA work dispatch blocked at AuthorizedMaestroEgress
2. Flag ON + Preview: resolve/list only; zero `/work`
3. Flag ON + Execute, first contact: confirmation; no work before confirm
4. Confirmation binds one candidate; Exact resume with prefer=resume
5. Confirmed resume never creates a new thread
6. Invalid session_ref rejected (no smart create)
7. Model session_ref / force_create cannot authorize
8. Legacy answer_vema_query cannot bypass egress (HttpMaestroClient token)
9. Gateway clarify / need_confirm spoken via Qwen3-TTS (real lifecycle)
10. Gateway running ACK spoken; local MQ completes after audio (not Cursor)
11. No fabricated remote-completion status
12. Ordinary chat mascot returns to Ready after playback drain
13. Faithful operator prompt (no hijack essay from simple markers)
14. Duplicate client_request_id idempotent
15. Discord-origin / [source:vema] unchanged on Maestro
16. Rollback: no unsafe bypass flag; work stays fail-closed

## Evidence

Unit: `tests.test_vema_authorized_egress_130`
Logs: `vema.authz.*`, `tts.lifecycle`, zero work POSTs on resolve/Preview
