# VEGA Core — memory and context architecture

## Information types

| Type | Store | Compactable | Authorizes actions? |
| --- | --- | --- | --- |
| Conversational | `ConversationMemory` chronological list | Yes (plain content) | No |
| Ambient | `AmbientMemory` (TemporalBuffer-shaped) | N/A (expire/Clear) | **Never** |
| Operational | `OperationalState` | **No** | Host-owned only |

## Authorization boundary

| Enforced deterministically (host) | Depends on model interpretation |
| --- | --- |
| `execute_allowed` defaults **False**; only trusted host state may set True | Whether to **propose** an action in `actions[]` for a given user utterance |
| Preview / denied path never calls collectors | Wording of acknowledgement or final speech |
| Ambient never flips `execute_allowed` | Whether ambient text influences the proposal |
| Model JSON never grants execution permission | Prompt policy (“act only on explicit user requests”) |
| Response-only follow-up rejects / never dispatches `actions` | Quality of verified-result formatting |
| Cancel / stale checks before publish and history commit | — |
| Unverified success speech (e.g. “Done.”) is not published or stored on deny/fail | — |

No semantic keyword routers. Authorization is a host gate, not NLP.

## Context assembly (each request)

1. System prompt (`prompts/system.txt`)
2. Compacted conversation history (cleaned user/assistant text, including silent / operation markers)
3. Optional verified operation result (trusted host data)
4. Optional bounded ambient block (request-only, untrusted)
5. Current user request

Budget checks include system, schema, history, ambient, current request, verified result, and generation reserve (`num_predict`). Oversized current requests fail closed.

## Turn flow (bounded, max 2 inferences)

1. Propose round: full schema (`speech` / `display` / `actions`).
2. If actions and `execute_allowed`: optional `ack` event, then dispatch once per operation.
3. On verified success: response-only round (`speech` / `display` only). Actions rejected.
4. `final` event with verified user-facing text. History commit only after cancel checks.

Denied / failed ops emit `failure`, store an `[operation_failure]` marker, and never store model success speech.

## Compaction

- Counts **actual message content characters** (not `str(object)` repr).
- Includes system + schema + ambient + current + verified overhead.
- Drops oldest complete exchanges when over high watermark.
- Preserves turn-boundary markers (`[silent_turn]`, `[operation_turn_no_speech]`, …).
- No LLM summarization in this phase.
- Operational IDs are outside history and survive compaction.
- Simulated clocks injectable; `monotonic_clock` / `TemporalBufferAdapter` ready for live.

## Structured response

- `schema/response.schema.json` — propose round
- `schema/response_only.schema.json` — post-operation round

```
speech = response.get("speech")
display = response.get("display", speech)
actions = response.get("actions", [])  # propose round only
```

## Local operations

Initial supported operation: `system_status` (read-only).

Qwen proposes via `actions[]`. Python validates, authorizes (Preview/Execute), executes at most once per op per turn, records verified results. No keyword Mac forcing. No native tool-calling API.

## Events (MQ / TTS compatible)

Optional `on_event(kind, payload)`:

- `ack` — optional pre-dispatch acknowledgement (Execute only)
- `final` — verified user-facing speech/display
- `failure` — denied / failed op (includes rejected model speech)
- `canceled` — turn aborted; no history mutation after cancel
