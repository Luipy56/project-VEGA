# Progressive interventions PoC — findings (2026-12-15)

## Environment

- pydantic-ai **2.81.0**
- API used: `Agent.run_stream_events()` (VEGA production already uses this)
- Also available: `run_stream()`, `iter()`, `run()`
- Model: `qwen3.5:9b` via Ollama `127.0.0.1:11434`
- Speech layer for this run: **mock** (no Qwen3-TTS load)

## Scenario results (mock speech)

| Scenario | first_event_ms | first_intervention_ms | final_ms | tool_calls | llm_calls |
|----------|----------------|----------------------|----------|------------|-----------|
| A fast answer | ~2127 | none (correct) | ~4199 | 0 | 1 |
| B slow tool (2.5s) | ~527 | **~1213** (tool-start ack) | ~4512 | **1** | 1 |
| C long prose | ~144 | none (gated) | ~4943 | 0 | 1 |

## Verdict: **GO with limits**

### What works

1. **One agent run** is enough. Tool lifecycle events (`FunctionToolCallEvent` / `FunctionToolResultEvent`) fire while the same `run_stream_events` pass continues.
2. On **verified tool start**, a **generic acknowledgment** (`I'll check that, sir.`) can be emitted with **zero extra LLM calls**.
3. Fast answers (A) do not need an ack.
4. Final answer still arrives after the tool completes; tool executed **once**.

### Limits / risks

1. **Thinking / provisional text** still appears as early `text_delta` events before `FinalResultEvent`. Production VEGA already gates speech on `FinalResultEvent` + thinking filter — the PoC must keep that gate. Do **not** speak pre-final deltas as user interventions.
2. **Slow reasoning without tools (C)** does not yield a clean “first useful sentence” as an independent intervention under FinalResult gating; early deltas are often thinking. Useful progressive speech for C remains **authorized final streaming**, not a separate pre-answer.
3. Mock consumer spoke token-ish fragments after `final_marker` (no phrase coalesce). Production speech scheduler already coalesces; integration must reuse it.
4. Real Qwen3-TTS overlap with a running tool was **not** measured in this pass (`--speech mock` only).

## Integration complexity

**Low–medium.** VEGA already:

- streams with `run_stream_events`
- emits `on_tool_started` → speech scheduler ack path
- gates speech until `FinalResultEvent`

The PoC confirms the **event-driven tool-ack** policy is viable. A production patch should tighten policy (one generic ack, never before tool start, never duplicate in final) rather than invent a second harness.

## Recommendation

- **GO** for tool-verified progressive ack on the existing patch line.
- **Do not** invent early spoken interventions from ungated thinking deltas.
- Next production PATCH (when Luipy asks): wire policy + tests only; no new agent stack.
