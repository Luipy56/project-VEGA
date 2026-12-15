# VEGA 0.0.125 RCA - Stale GUI response state

## Symptom (0.0.124 acceptance)

Queue panel showed Running: Charlie / pending Delta, but main RESPONSE still showed Bravo Completed and mascot Ready.

## Root cause

Message Queue FIFO and TTS drain were correct. The Aqua UI applied each completed outcome with `applyOutcome`, which:

1. Set header status to **Ready** on every Completed outcome.
2. Wrote that turn text into the RESPONSE panel.
3. Did **not** reset the panel when the next MQ request was dispatched.

`applyQueueSnapshot` updated only the Queue strip. When Bravo completed and Charlie was already (or soon) active, Bravo`s outcome could remain visible - or a late Bravo callback could overwrite Charlie`s Processing state - because outcomes were not gated by `mq_request_id`.

## Fix

- Track `activeMqRequestId` from the Python queue snapshot.
- On active id change: `presentActiveMqTurn` clears prior presentation and shows Processing.
- `shouldApplyMqOutcome` ignores outcomes whose `mq_request_id` differs from the active id while work remains.
- Status after outcome stays Processing/Speaking while queue or TTS is active.

MQ scheduling and SpeechQueue drain were not modified.
