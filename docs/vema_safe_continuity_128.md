# Safe VEMA session continuity (0.0.128)

Flag: `[vema] safe_session_continuity` (default `false`).

When enabled:

1. Strip model `session_ref` and `force_create`.
2. If a confirmed binding exists → `POST /work` with that ref only.
3. Else → `query list_sessions` (no work), present candidates, wait for user yes/number/create.
4. After confirm → persist binding → execute resume or create.
5. MRU (`vema_session_cache`) remains prompt sugar only.

Primary invariant: only a verified, authorized, user-confirmed binding decides where Maestro executes.
