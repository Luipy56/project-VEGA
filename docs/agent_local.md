# Agent Local harness (VEGA)

## Goal

Use Cursor **Agent Local** (`agent-local` / `agent-cli-local`) as the Qwen harness on the Mac, with **local Ollama only**. Maestro VEMA remains the remote work gateway. Maestro's own remote Ollama path is **not** used.

## Install (homemac)

Verified source (inspect before pipe):

```bash
curl -fsSL 'https://cursor.com/internal-local-install-nHZIc6RZgTXIfai0aO?darwin=true&channel=prod' -o /tmp/al-install.sh
# review /tmp/al-install.sh — downloads downloads.cursor.com/lab/<ver>/darwin/arm64/agent-cli-local-package.tar.gz
bash /tmp/al-install.sh
```

- Binary: `~/.local/bin/agent-local` → `~/.local/share/cursor-agent-local/versions/<ver>/cursor-agent-local`
- Does **not** overwrite `cursor-agent` / Grok `agent`.

## Config

```toml
[agent]
backend = "agent_local"          # or "ollama_structured" to roll back

[agent_local]
enabled = true
model = "qwen3.5:9b"
base_url = "http://127.0.0.1:11434"
api_key = "ollama"
local_only = true
session_persistence = false
timeout_seconds = 180
mode = "ask"
```

`local_only=true` rejects non-loopback provider URLs and strips remote API key env vars from the child process.

## Privacy

- Default: chats under `.runtime/agent-local/chats` (gitignored) via `CURSOR_CHATS_DIR`.
- `session_persistence=false` clears those stores when the conversation is reset / client reset.
- Ambient speech is not written into Agent Local sessions by this adapter.

## Tool boundary

Agent Local runs with `--mode ask` (read-only coding tools) and a workspace `cli-config.json` deny list. VEMA tools are executed in Python:

| action | meaning |
|--------|---------|
| `answer` | Local reply |
| `maestro_work` | `POST /vema/v1/work` (no prefer=create unless force) |
| `maestro_request_status` | Request status |
| `maestro_session_meta` | Session metadata |
| `maestro_list_sessions` | Explicit session/catalog list only |
| `clarify` | Ask the user |

Project investigation must use `maestro_work`, never list-sessions counts.

## Rollback

Set `[agent] backend = "ollama_structured"` (legacy structured Qwen loop via `context/ollama_client.py`).

## Known limitations

- Agent Local still injects a coding-oriented system prompt; VEGA counters with a strong JSON contract + workspace `AGENTS.md`.
- `--print` historically grants broad tool access; VEGA never passes `--yolo`/`--force` and prefers `--mode ask`.
- Authless mode may still contact Cursor update endpoints; inference itself is local Ollama. Do not claim fully offline until network capture confirms.
- SSH sessions may hit macOS keychain locks; the adapter sets `AGENT_CLI_CREDENTIAL_STORE=file` and `--authless`. GUI Aqua launches should still be smoke-tested by the operator.
