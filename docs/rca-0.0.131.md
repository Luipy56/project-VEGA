# VEGA 0.0.131 RCA — confirmation non-determinism after 0.0.130

## Symptoms (0.0.130 human acceptance)

1. Confirmation depended on Qwen/Laya re-calling tools with yes/no text → fabricated Maestro ACKs and missed binds.
2. Resolve listed unverified / untitled sessions; `awhdawd` treated like a session reference.
3. Message Queue hung after Rejected turns with no audio (`UnexpectedModelBehavior`).
4. No explicit Confirm/Reject UI; voice parsing alone was insufficient.
5. Full candidate dumps were spoken instead of a short English summary.

## Root causes

1. Confirmation lived inside `decide_safe_work` / tool re-entry, so the LLM remained in the loop.
2. `AuthorizedMaestroEgress.resolve_sessions` dumped raw `list_sessions` without verified-metadata filtering or marker exact-match.
3. `SpeechQueue.wait_turn_drain` created an orphan `Future` when no speech was configured for the epoch, blocking MQ until timeout.
4. MQ always invoked `speech_waiter` even for Rejected/Error outcomes.

## Fix (0.0.131)

1. Python-owned `VemaConfirmationMachine` intercepts Confirm/Reject/select before LLM.
2. Separate phases: candidates → selected → bound → execute authorization ticket.
3. Marker lookup uses verified Maestro metadata (`vs_*` + title/project); fail closed on miss.
4. Aqua Confirm/Reject controls; structured `vema_candidates` in outcomes.
5. MQ skips speech wait on Rejected/Error; `wait_turn_drain` returns `silent_no_audio` when no Future.
6. Short TTS summary via Qwen3-TTS Reference B; details stay in Aqua.
7. Preserve 0.0.130 egress gate + `resume_only`.

## Rollback

```bash
git checkout v0.0.130
# or: git revert <0.0.131 commit>
```

Work remains fail-closed at AuthorizedMaestroEgress; there is still no unsafe bypass flag.
