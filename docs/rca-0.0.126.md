# RCA 0.0.126 — S/N unresponsive / double-cancel

## Symptom

STOP/NEXT felt dead. Operators clicked repeatedly. Run `1db895e4e975`:
Bravo canceled at 20:59:16.939, Charlie dispatched at 20:59:16.952, UI
logged first cancel at 20:59:17.068 (~129 ms), second click at 20:59:19.006
canceled Charlie.

## Root cause

1. `stop_next()` canceled whatever was active with no target id.
2. GUI enabled the control again before the next active turn was established.
3. Second click therefore canceled the successor turn.

## Fix

- `MessageQueue.stop_next(target_request_id=...)` no-ops when active != target.
- GUI captures `activeMqRequestId` at click, shows `Stopping...`, disables until
  the queue snapshot shows a different active id (or idle).
- Timestamps: client click, handler entry, cancel applied, audio terminated, GUI ack.


## Measured latency (0.0.126 ship)

In-process MQ path (no pywebview; `client_click_ms` set just before `stop_next`):

| Segment | Typical |
| --- | --- |
| handler entry → cancel applied | ~0.02 ms |
| click → cancel applied (2 ms simulated hop) | ~2.5 ms |
| click → ack (includes cancel_hooks) | ~5.8 ms |
| 20-sample click→cancel (in-process) | sub-millisecond to low-ms |

Evidence run `1db895e4e975` (0.0.125) showed ~129 ms from cancel to UI `mq.stop_next` log. Live GUI now logs `client_click_ms`, `click_to_handler_ms`, and `click_to_ack_ms` on each S/N for field measurement of the pywebview hop.
