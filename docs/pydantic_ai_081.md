# VEGA 0.0.81 — Conversational Pydantic AI prompt

## Diagnosis

The 0.0.80 GUI failure on “What is VEGA, in one sentence?” was not a GUI bug.
`context/prompts/pydantic_ai.md` told the model to **choose one tool** and never
said that ordinary chat is valid. The comma + “in one sentence” was read as a
truncated request (missing object after VEGA), so Qwen asked for clarification.

No hardcoded special case for that sentence. The prompt now states identity,
when to answer directly, and when Maestro tools apply.

## Stack

- Stable instructions: `context/prompts/pydantic_ai.md` (Agent `instructions`)
- Tool schemas/docstrings on the Pydantic Agent
- Host guards: local capability, duplicate work, request-id validation
- History: Pydantic `message_history` (not manually replayed)

Default backend is unchanged (`agent_local`).
