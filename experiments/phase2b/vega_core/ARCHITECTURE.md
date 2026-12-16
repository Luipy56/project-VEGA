# VEGA Core — memory and context architecture

## Information types

| Type | Store | Compactable | Authorizes actions? |
| --- | --- | --- | --- |
| Conversational | `ConversationMemory` chronological list | Yes (plain content) | No |
| Ambient | `AmbientMemory` (TemporalBuffer-shaped) | N/A (expire/Clear) | **Never** |
| Operational | `OperationalState` | **No** | Host-owned only |

## Context assembly (each request)

1. System prompt (`prompts/system.txt`)
2. Compacted conversation history (cleaned user/assistant text)
3. Optional verified operation result (trusted host data)
4. Optional bounded ambient block (request-only, untrusted)
5. Current user request

Ambient and current request are combined only in the outgoing user message.
Raw ambient blocks are never appended permanently to conversation history.

## Compaction

- Counts **actual message content characters** (not `str(object)` repr).
- Includes system + schema overhead as distinct budget costs.
- Drops oldest complete exchanges when over high watermark.
- No LLM summarization in this phase.
- Operational IDs are outside history and survive compaction.

## Structured response

See `schema/response.schema.json`.

```
speech = response.get("speech")
display = response.get("display", speech)
actions = response.get("actions", [])
```

Invalid JSON / unknown fields / unsupported ops → fail closed; no TTS of raw JSON.

## Local operations

Initial supported operation: `system_status` (read-only).

Qwen proposes via `actions[]`. Python validates, authorizes (Preview/Execute), executes, records verified results. No keyword Mac forcing. No native tool-calling API.

## Streaming / progressive responses

Prototype prefers complete validated JSON before dispatch.
Future optimization (documented only): progressive ack / progress / final over MQ+TTS without speaking partial JSON.
