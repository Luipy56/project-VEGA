# Pydantic AI routing (0.0.78)

Default backend stays `agent_local`. This change only affects `backend = "pydantic_ai"`.

## What changed

- Shorter VEGA prompt: a project status question is `maestro_work`, not `maestro_request_status`.
- Tool docstrings state that a project name is not a request id.
- Host rejects project-like ids (spaces, dots, title-with-hyphen such as `Helio-3`) before any mock or VEMA call.
- Rejection is `{"ok": false, ...}` so the model can call `maestro_work` instead.
- Empty status calls reuse the last verified request id from a RAM ledger.
- Unknown but well-formed ids (`req_abc`, uuid, hex) are still allowed through. Mocks return `unknown_request` unless the id is in the fixture set.

## Eval (real `qwen3.5:9b`, local Ollama, one call at a time)

Thermal: `pmset -g therm` reported no warning. Full 57-case suite was not run.

Compared with 0.0.77 (1/5 `maestro_work`, and `RTF.de` used as a request id):

- Named-project investigations: **7/7** `maestro_work`. No successful status result built from a project name. `RTF.de` went to `maestro_work`.
- Explicit `req_abc`: tool `maestro_request_status` with that id, state `running` from the known mock.
- Tool memory: Helio-3 work returned `req_test_001`; the next turn called `maestro_request_status` with `req_test_001`.
- Context-free "continue the previous work on that project" (no prior turn): the model asked which project and called no tool. That is the right behavior for this isolated prompt. The harness first scored it as a `maestro_work` miss (7/8). It is not a named-project routing failure.
- Session list and a general question selected the expected tools.

## Still open

Some investigations call `maestro_work` more than once in the same turn (Satisfecho POS, Lumen Archive) before the final answer. That is extra work, not a wrong first tool.

Do not promote `pydantic_ai` to the default on this sample alone.
