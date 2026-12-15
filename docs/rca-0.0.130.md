# RCA 0.0.130

Legacy `answer_vema_query` posted `/vema/v1/work` outside SessionBindingStore and ignored Preview.
`force_create=false` still allowed Maestro smart create when session_ref/prefer were empty.
VEMA returns skipped SpeechScheduler; MQ drained a stale epoch as complete.

Fix: AuthorizedMaestroEgress sole work boundary (token-gated HttpMaestroClient; no unsafe bypass).
Maestro resume_only / prefer=resume never creates. Host English TTS for VEMA results.
