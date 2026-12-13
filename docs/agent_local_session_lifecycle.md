# Agent Local session lifecycle (VEGA 0.0.75 findings)

Evidence from code inspection of `context/agent_local_*.py` and live harness runs.
Runtime behavior was not changed for this investigation.

## Answers (inspection)

1. **How a session is created**  
   `AgentLocalClient.create_chat()` runs `agent-local create-chat` and reads a UUID from stdout. Orchestration caches it in module-global `_active_chat_id` via `_ensure_chat()`.

2. **How the session ID is obtained**  
   Last non-empty stdout line of `create-chat` (UUID string).

3. **Where state is stored**  
   On disk under the isolated runtime (`CURSOR_CONFIG_DIR` / `CURSOR_CHATS_DIR`), typically `.runtime/agent-local*/config/chats/<hash>/<chat_id>/store.db` (SQLite blobs). Not RAM-only. Default VEGA config sets `session_persistence = false`, which clears those stores when `clear_agent_local_conversation()` / `reset_agent_local_client()` runs.

4. **How subsequent turns resume**  
   Each turn invokes a **new** CLI process with `--resume <chat_id>`.

5. **CLI process reuse**  
   **Not reused.** Per-turn `subprocess.Popen` → exit. Resume relies on on-disk chat store, not a long-lived agent daemon.

6. **Does VEGA reinject historical messages?**  
   **No conversation replay.** `_build_turn_prompt` sends: contract (`agent_local.md`) + current user request + optional pending-clarify block + optional **Maestro MRU cache** (`recent_N` hints). It does **not** append prior VEGA turns or prior Agent Local transcripts.  
   Note: the full VEGA JSON contract text is re-sent every turn (instruction sticky), which is not the same as replaying user/assistant history.

7. **Tool calls / tool results in Agent Local**  
   Agent Local runs in `--mode ask` and returns JSON actions. **VEMA tools execute in Python** (`execute_agent_local_action`). Tool results are returned to the GUI / `record_vega_turn` but are **not written back** into the Agent Local chat store. Therefore Agent Local does **not** own a durable tool ledger unless the user (or a future writeback) mentions results in a later turn.

8. **When the Agent Local subprocess terminates**  
   Normal after each turn. Chat store remains on disk until cleared.

9. **When VEGA exits / restarts**  
   In-memory `_active_chat_id` is lost. On-disk chats remain until ephemeral clear. A new VEGA process can resume only if it still knows the chat id (today: not persisted across app restarts in VEGA’s own state — only Agent Local’s store survives). Documented by harness; privacy policy unchanged.

10. **Independent simultaneous sessions**  
    Supported at the CLI level (distinct chat ids / store paths). VEGA orchestration currently keeps a **single** `_active_chat_id` for the app. Isolation is proven at the client/API layer by the harness using two chat ids.

## Local inference lock

- `--authless --base-url http://127.0.0.1:11434/v1 --local-agent-api-key ollama --model qwen3.5:9b`
- `local_only=true` rejects non-loopback URLs
- Child env strips `CURSOR_API_KEY`, `OLLAMA_HOST`, etc.

## Security boundary (as designed)

- `--mode ask` (no `--yolo` / `--force`)
- Workspace `.cursor/cli-config.json` deny list for Shell/Write/Edit/…
- Host-boundary allowlist of VEMA tool names only

## Architectural implication for “genuine agent memory”

| Layer | Owns history? |
|-------|----------------|
| Agent Local chat store | User/assistant text turns via `--resume` |
| VEGA prompt builder | Does not replay history |
| VEMA tool results | Host-side only unless fed back |

Harness categories `session-memory` / `session-resume` / `session-isolation` test Agent Local text memory.  
`tool-memory.as_shipped_no_writeback` intentionally measures the missing tool-ledger writeback.
