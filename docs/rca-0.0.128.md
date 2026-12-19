# VEGA 0.0.128 — Safe VEMA session continuity

## Risk

Wrong Maestro session selection can run destructive work in the wrong project.

## Protocol audit (reuse)

- Maestro: existing VEMA gateway, SessionStore, ledger, thread queues, opaque `session_ref`.
- Transport: `127.0.0.1:18765` → Maestro `8765` via `lhz` LocalForward.
- Discord provenance: gateway injects `[source:vema]` (authenticated path).

## VEGA gaps closed

1. Model `session_ref` / `force_create` untrusted when `safe_session_continuity` is on.
2. Persistent confirmed `SessionBindingStore` (MRU ≠ confirmed).
3. resolve → confirm → execute without work side effects on resolve.
4. Feature flag default **off**.

## Rollback

Set `safe_session_continuity = false` (default) or checkout `v0.0.127`.
