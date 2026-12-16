# VEGA v1 Phase 1 — Memory reliability (evidence)

Branch: `vega/v1-phase1-memory` from tag `v0.0.127` (`3d12ba3`).
Worktree: `/Users/luipy/Repos/project-VEGA-v1-phase1-memory`
Main (`project-VEGA` @ `c0e3680`) and production app: **untouched**.
No TTS / Laya / MQ / GUI / prompt / model / VEMA feature changes.
No production deployment.

Attached Discord patch file was **not present** in thread attachments at run time.
Fix follows the GO contract and prior harness proof: Mac selection on bare user
request; preserve assembled context sent to Qwen.

## 1. Ambient overwrite fix

### Bug (v0.0.127)

```python
model_user_text, ambient_mode = _ambient_model_user_text(buffer, cleaned)
...
_forced_tool, model_user_text = _force_mac_awareness_tool(deps, cleaned)
```

`_force_mac_awareness_tool` always returned from `query` (= `cleaned`).
Even with **no** Mac tool it returned `(None, cleaned)`, wiping ambient.

### Fix

- Signature: `_force_mac_awareness_tool(deps, query, *, assembled_user_text=None)`
- `select_mac_awareness_tool(query)` still uses bare current request only
- Return / augment uses `assembled_user_text` when provided
- Call site passes `assembled_user_text=model_user_text` after ambient pack

## 2. SlidingWindowCompaction investigation

| Item | Finding |
|------|---------|
| Import path | `pydantic_ai_harness.compaction.SlidingWindowCompaction` (docs) |
| In `pydantic-ai` 2.81.0 | **Not present** |
| In `pydantic-ai-slim[openai]` | **Not present** |
| Cost | Zero-LLM; drops oldest messages; preserves tool pairs; inserts `CompactionPart` note |
| Trigger | Pair with `CompactionThreshold` |
| vs `maybe_compact` | Same idea (tail keep + tool-pair cut). Host version also injects a summary user prompt and protects ledger ids |
| `result.conversation` | Harness docs: may keep **full** history including dropped messages for stores |
| Carry compacted | Use `result.all_messages()` as next `message_history` when compacted view must persist |
| Phase 1 decision | **Keep** custom `maybe_compact`. Do **not** add `pydantic-ai-harness` yet |

NativeCompaction was the wrong capability for Ollama (confirmed earlier).

## 3. Conversation / messages / tool pairing

Offline `TestModel` multi-turn:

- Prior user text appears in subsequent `all_messages()`
- `len(result.conversation.messages) == len(result.all_messages())` for plain turns
- Host `_cut_preserving_tool_pairs` still refuses to orphan tool results

## 4. `pydantic-ai-slim[openai]` isolated check

Isolated venv under worktree `experiments/slim_openai_probe/` (not project deps).
See `slim_probe_result.json`. Required imports for current VEGA path succeed
with slim+openai. SlidingWindow needs a **separate** harness package later.

## 5. Heat / inference policy

No new heavy live Qwen benchmarks. Regression tests use mocks / `TestModel` only.
Maestro remote work stays disabled in tests (`_execute_allowed=False`, mock handlers).

## 6. Gitignored / config caution

Worktree created from tag only. Tracked `config.toml` is the v0.0.127 blob.
Did **not** copy production `.env` / `config.local.toml` into the branch.
`.venv` is a symlink to main venv for pytest; not committed.
