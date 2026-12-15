"""One-agent-run harness using pydantic-ai run_stream_events (no second LLM)."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel, Field
from pydantic_ai import Agent, RunContext
from pydantic_ai.messages import (
    FinalResultEvent,
    FunctionToolCallEvent,
    FunctionToolResultEvent,
)
from pydantic_ai.models.ollama import OllamaModel
from pydantic_ai.providers.ollama import OllamaProvider


class PocDeps(BaseModel):
    tool_delay_s: float = 2.5
    tool_calls: int = 0


class SimulatedStatus(BaseModel):
    ok: bool = True
    state: str = "running"
    detail: str = ""


@dataclass
class TimelineEvent:
    t_ms: float
    kind: str
    detail: str = ""
    text: str = ""


@dataclass
class RunTrace:
    scenario: str
    user: str
    events: list[TimelineEvent] = field(default_factory=list)
    final_text: str = ""
    llm_calls: int = 1  # one agent run by construction
    tool_calls: int = 0
    first_event_ms: float | None = None
    first_intervention_ms: float | None = None
    first_audio_ms: float | None = None
    final_ms: float | None = None
    ack_text: str = ""
    notes: list[str] = field(default_factory=list)

    def mark(self, t0: float, kind: str, *, detail: str = "", text: str = "") -> None:
        t_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        self.events.append(TimelineEvent(t_ms=t_ms, kind=kind, detail=detail, text=text))
        if self.first_event_ms is None:
            self.first_event_ms = t_ms
        if kind == "intervention" and self.first_intervention_ms is None:
            self.first_intervention_ms = t_ms
        if kind == "audio_start" and self.first_audio_ms is None:
            self.first_audio_ms = t_ms
        if kind == "final":
            self.final_ms = t_ms


SpeechConsumer = Callable[[str, str], None]  # text, kind


def build_agent(*, model: str, base_url: str) -> Agent[PocDeps, str]:
    ollama = OllamaModel(model, provider=OllamaProvider(base_url=base_url))
    agent: Agent[PocDeps, str] = Agent(
        ollama,
        deps_type=PocDeps,
        output_type=str,
        instructions=(
            "You are VEGA PoC. Answer in clear concise English. "
            "No emoji, no Markdown, no JSON in user-facing answers. "
            "When the user asks to check a simulated service, call "
            "check_simulated_service exactly once, then summarize the result."
        ),
    )

    @agent.tool
    async def check_simulated_service(ctx: RunContext[PocDeps]) -> str:
        """Check status of the simulated service (intentionally slow)."""
        ctx.deps.tool_calls += 1
        delay = float(ctx.deps.tool_delay_s)
        await asyncio.sleep(delay)
        payload = SimulatedStatus(
            ok=True,
            state="healthy",
            detail=f"simulated service OK after {delay:.1f}s",
        )
        return payload.model_dump_json()

    return agent


async def run_once(
    *,
    scenario: str,
    user: str,
    agent: Agent[PocDeps, str],
    deps: PocDeps,
    speech: SpeechConsumer | None = None,
    ack_on_tool: bool = True,
    ack_text: str = "I'll check that, sir.",
) -> RunTrace:
    """Single run_stream_events pass. Optional ack on verified tool start only."""
    trace = RunTrace(scenario=scenario, user=user)
    t0 = time.perf_counter()
    authorized = False
    provisional = ""
    spoken_ack = False

    def speak(text: str, kind: str) -> None:
        if not text or speech is None:
            return
        speech(text, kind)
        trace.mark(t0, "audio_start" if kind != "final" else "audio_final", text=text, detail=kind)

    async with agent.run_stream_events(user, deps=deps) as stream:
        async for event in stream:
            if isinstance(event, FunctionToolCallEvent):
                part = getattr(event, "part", None)
                tool = str(getattr(part, "tool_name", "") or getattr(part, "name", "") or "")
                trace.mark(t0, "tool_started", detail=tool)
                # Verified tool start → optional generic ack (no extra LLM).
                if ack_on_tool and not spoken_ack and tool:
                    spoken_ack = True
                    trace.ack_text = ack_text
                    trace.mark(t0, "intervention", text=ack_text, detail="tool_start_ack")
                    speak(ack_text, "acknowledgement")
            elif isinstance(event, FunctionToolResultEvent):
                trace.mark(t0, "tool_result")
                trace.tool_calls = int(deps.tool_calls)
            elif isinstance(event, FinalResultEvent):
                authorized = True
                trace.mark(t0, "final_marker")
                if provisional.strip():
                    # Authorize held provisional as start of final answer path.
                    speak(provisional.strip(), "fragment")
                    provisional = ""
            else:
                # Incremental text parts (may be provisional before FinalResultEvent).
                chunk = _text_from_event(event)
                if not chunk:
                    continue
                trace.mark(t0, "text_delta", text=chunk[:80])
                if not authorized:
                    provisional += chunk
                else:
                    speak(chunk, "fragment")

    # Prefer graph final output if available via last AgentRunResultEvent — harness
    # uses result from stream context when present.
    # Fallback: authorized provisional.
    final = provisional.strip()
    # Re-run is forbidden; pull final from agent messages if stream stored them.
    # For this PoC we ask the model once; retrieve via a lightweight non-stream run
    # would violate "one run". Keep stream-accumulated authorized text only.
    if not final and authorized:
        final = ""
    # If stream yielded AgentRunResultEvent with output, capture it.
    # (Handled below by caller if needed.)
    trace.final_text = final
    if final:
        speak(final, "final")
        trace.mark(t0, "final", text=final[:120])
    else:
        trace.notes.append("no_final_text_in_stream_accumulation")
    trace.tool_calls = int(deps.tool_calls)
    trace.llm_calls = 1
    return trace


def _text_from_event(event: Any) -> str:
    """Best-effort extract of incremental text from pydantic-ai stream events."""
    # Mirror VEGA's _text_chunk_from_stream_event lightly.
    for attr in ("delta", "content", "text", "part"):
        val = getattr(event, attr, None)
        if isinstance(val, str) and val:
            return val
        if val is not None and hasattr(val, "content"):
            c = getattr(val, "content", None)
            if isinstance(c, str):
                return c
    # PartDeltaEvent style
    delta = getattr(event, "delta", None)
    content_delta = getattr(delta, "content_delta", None) if delta is not None else None
    if isinstance(content_delta, str):
        return content_delta
    return ""


async def capture_final_output(
    *,
    scenario: str,
    user: str,
    agent: Agent[PocDeps, str],
    deps: PocDeps,
    speech: SpeechConsumer | None = None,
    ack_on_tool: bool = True,
) -> RunTrace:
    """Like run_once, but also reads AgentRunResultEvent.output for the true final."""
    from pydantic_ai.run import AgentRunResultEvent

    trace = RunTrace(scenario=scenario, user=user)
    t0 = time.perf_counter()
    authorized = False
    provisional = ""
    spoken_ack = False
    final_out = ""
    spoken_parts: list[str] = []

    def speak(text: str, kind: str) -> None:
        nonlocal spoken_parts
        text = (text or "").strip()
        if not text:
            return
        if kind != "acknowledgement" and text == trace.ack_text:
            return  # never re-speak ack as answer
        if speech is not None:
            speech(text, kind)
        spoken_parts.append(text)
        trace.mark(
            t0,
            "audio_start" if kind != "final" else "audio_final",
            text=text[:160],
            detail=kind,
        )

    async with agent.run_stream_events(user, deps=deps) as stream:
        async for event in stream:
            if isinstance(event, AgentRunResultEvent):
                result = getattr(event, "result", None)
                final_out = str(getattr(result, "output", None) or "")
                trace.mark(t0, "run_result", text=final_out[:120])
                continue
            if isinstance(event, FunctionToolCallEvent):
                part = getattr(event, "part", None)
                tool = str(getattr(part, "tool_name", "") or getattr(part, "name", "") or "")
                trace.mark(t0, "tool_started", detail=tool)
                if ack_on_tool and not spoken_ack and tool:
                    spoken_ack = True
                    trace.ack_text = "I'll check that, sir."
                    trace.mark(
                        t0,
                        "intervention",
                        text=trace.ack_text,
                        detail="tool_start_ack",
                    )
                    speak(trace.ack_text, "acknowledgement")
            elif isinstance(event, FunctionToolResultEvent):
                trace.mark(t0, "tool_result")
            elif isinstance(event, FinalResultEvent):
                authorized = True
                trace.mark(t0, "final_marker")
            else:
                chunk = _text_from_event(event)
                if not chunk:
                    continue
                trace.mark(t0, "text_delta", text=chunk[:80])
                if not authorized:
                    provisional += chunk
                else:
                    speak(chunk, "fragment")

    trace.final_text = (final_out or provisional).strip()
    if trace.final_text:
        # Speak remainder if stream never authorized deltas (common when model
        # only emits output on AgentRunResultEvent).
        already = " ".join(spoken_parts)
        if trace.ack_text and already.startswith(trace.ack_text):
            already = already[len(trace.ack_text) :].strip()
        if not already or not trace.final_text.startswith(already[:40] if already else ""):
            speak(trace.final_text, "final")
        elif len(trace.final_text) > len(already):
            speak(trace.final_text[len(already) :].strip(), "final")
        trace.mark(t0, "final", text=trace.final_text[:160])
    else:
        trace.notes.append("empty_final")
    trace.tool_calls = int(deps.tool_calls)
    if spoken_ack and trace.ack_text and trace.ack_text in trace.final_text:
        trace.notes.append("ack_text_appeared_in_final")
    return trace
