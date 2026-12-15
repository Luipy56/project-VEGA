# VEGA 0.0.122 - Unified Message Queue

## Layers

1. **Message Queue** (`context/message_queue.py`) - FIFO coordinator for complete assistant turns (user now; external producers later). Thread-safe. At most one `running` item.
2. **Turn Executor** - existing `CommandService.process_text` / Laya / Qwen / tools. Preview/Execute frozen on the queue item at enqueue time.
3. **SpeechQueue / SpeechScheduler** - unchanged. A turn stays active until processing finishes AND associated speech drains (or STOP/NEXT cancels).

## Lifecycle

`queued -> running -> completed | failed | canceled`

- **RUN** calls `Api.submit` -> `MessageQueue.enqueue` (never preempts).
- Idle queue: worker starts immediately.
- Busy/speaking: item waits in FIFO.
- **STOP/NEXT** (`Api.stop_next` / Cancel button): bump epoch, cancel service + speech, mark active canceled, start next pending (or Idle).
- Remove pending: `cancel_pending_request` does not touch the active turn.
- Bounded pending (default 8): overload returns a visible rejection (`queue_full`).

## GUI

- RUN remains enabled while processing/speaking so operators can enqueue.
- Cancel control labeled **STOP/NEXT**.
- Compact queue strip: active preview, pending count/list, per-item Remove.

## Out of scope (unchanged)

MAVE notifications, barge-in, SpeechQueue replacement, priority scheduling, persistent queue.
