#!/usr/bin/env python3
from __future__ import annotations

from dataclasses import dataclass, field

from pydantic_ai import Agent, Conversation, RunContext
from pydantic_ai.models.ollama import OllamaModel
from pydantic_ai.providers.ollama import OllamaProvider
from pydantic_ai.usage import UsageLimits


@dataclass
class Deps:
    calls: list = field(default_factory=list)


def main() -> None:
    model = OllamaModel(
        "qwen3.5:9b",
        provider=OllamaProvider(base_url="http://127.0.0.1:11434/v1"),
    )
    agent = Agent(
        model,
        instructions=(
            "You are VEGA, a voice assistant. You are NOT a coding agent. "
            "Never search a filesystem. For project investigations call maestro_work. "
            "For status of a prior request call maestro_request_status with the request_id. "
            "Be concise."
        ),
        deps_type=Deps,
        retries=1,
    )

    @agent.tool
    def maestro_work(ctx: RunContext[Deps], prompt: str) -> str:
        """Ask Maestro to investigate or work on a named project."""
        ctx.deps.calls.append(("maestro_work", prompt))
        return (
            '{"session_ref":"vs_test_helio","request_id":"req_test_001",'
            '"state":"running"}'
        )

    @agent.tool
    def maestro_request_status(ctx: RunContext[Deps], request_id: str = "") -> str:
        """Check status of an existing Maestro request by request_id."""
        ctx.deps.calls.append(("maestro_request_status", request_id))
        return f'{{"request_id":"{request_id}","state":"running"}}'

    deps = Deps()
    conv = Conversation()
    limits = UsageLimits(request_limit=6, tool_calls_limit=4)
    r1 = agent.run_sync(
        "Check Helio-3 The Lab status read-only without changes.",
        conversation=conv,
        deps=deps,
        usage_limits=limits,
        timeout=120,
    )
    print("OUT1", r1.output)
    print("CALLS1", deps.calls)
    print("MSG_COUNT", len(conv.messages))
    r2 = agent.run_sync(
        "Has that investigation finished?",
        conversation=conv,
        deps=deps,
        usage_limits=limits,
        timeout=120,
    )
    print("OUT2", r2.output)
    print("CALLS2", deps.calls)


if __name__ == "__main__":
    main()
