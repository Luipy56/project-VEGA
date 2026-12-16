"""VEGA Core turn orchestrator (experimental)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from assemble import (
    Budget,
    assemble_ollama_messages,
    compact_conversation,
    content_chars,
    est_tokens,
    load_schema,
    load_system_prompt,
)
from dispatch import dispatch_actions, maybe_needs_followup_inference
from memory import MemoryBundle
from validate import parse_and_validate, route_outputs

ROOT = Path(__file__).resolve().parent

ResponseProvider = Callable[[list[dict[str, str]], dict[str, Any]], str]


@dataclass
class TurnResult:
    ok: bool
    speech: str | None
    display: str | None
    actions: list[dict[str, str]]
    action_results: list[dict[str, Any]]
    silent: bool
    validation_error: str | None = None
    assembly_meta: dict[str, Any] = field(default_factory=dict)
    compaction: dict[str, Any] | None = None
    measured_usage: dict[str, Any] | None = None
    data_class: str = "deterministic"
    outgoing_messages: list[dict[str, str]] = field(default_factory=list)


@dataclass
class VegaCore:
    memory: MemoryBundle = field(default_factory=MemoryBundle)
    budget: Budget = field(default_factory=Budget)
    root: Path = ROOT
    cancel_requested: bool = False
    execute_allowed: bool = True
    system_status_collector: Callable[[], dict[str, Any]] | None = None
    max_inference_rounds: int = 2  # 1 normal + optional follow-up after ops

    def __post_init__(self) -> None:
        self.system_prompt = load_system_prompt(self.root)
        self.schema = load_schema(self.root)
        self.schema_chars = len(json.dumps(self.schema, ensure_ascii=False))

    def _compact_if_needed(self) -> dict[str, Any] | None:
        kept, info = compact_conversation(
            self.memory.conversation.messages,
            budget=self.budget,
            system_chars=len(self.system_prompt),
            schema_chars=self.schema_chars,
        )
        if info is not None:
            self.memory.conversation.messages = kept
        return info

    def turn(
        self,
        user_text: str,
        *,
        provider: ResponseProvider,
        provider_data_class: str = "fixture_response",
        pack_ambient: bool = True,
    ) -> TurnResult:
        """One user turn. Provider returns raw JSON text (no live call required)."""
        if self.cancel_requested:
            return TurnResult(
                ok=False,
                speech=None,
                display=None,
                actions=[],
                action_results=[],
                silent=True,
                validation_error="canceled",
                data_class=provider_data_class,
            )

        self.memory.ambient.advance(1.0)
        compaction = self._compact_if_needed()

        rounds = 0
        verified: str | None = None
        last_validated: dict[str, Any] = {}
        action_results: list[dict[str, Any]] = []
        assembly_meta: dict[str, Any] = {}
        outgoing: list[dict[str, str]] = []
        measured_usage = None

        while rounds < self.max_inference_rounds:
            rounds += 1
            messages, meta = assemble_ollama_messages(
                self.memory,
                user_text=user_text if rounds == 1 else (
                    "Using only the verified operation result, produce the user-facing JSON response."
                ),
                system_prompt=self.system_prompt,
                verified_result=verified,
                include_ambient=pack_ambient and rounds == 1,
            )
            # Budget estimate includes schema overhead (distinct)
            meta["schema_chars"] = self.schema_chars
            meta["est_tokens_with_schema"] = est_tokens(
                meta["outgoing_content_chars"] + self.schema_chars
            )
            assembly_meta = meta
            outgoing = messages

            raw = provider(messages, {"format": self.schema, "round": rounds})
            try:
                validated = parse_and_validate(raw)
            except Exception as exc:  # noqa: BLE001
                return TurnResult(
                    ok=False,
                    speech=None,
                    display=None,
                    actions=[],
                    action_results=[],
                    silent=True,
                    validation_error=str(exc),
                    assembly_meta=assembly_meta,
                    compaction=compaction,
                    data_class=provider_data_class,
                    outgoing_messages=outgoing,
                )

            routed = route_outputs(validated)
            last_validated = validated
            actions = list(routed["actions"])

            # Persist conversational memory only after successful validation
            if rounds == 1:
                self.memory.conversation.add_user(user_text)

            if actions:
                try:
                    action_results = dispatch_actions(
                        actions,
                        execute_allowed=self.execute_allowed,
                        cancel_requested=self.cancel_requested,
                        system_status_collector=self.system_status_collector,
                    )
                except Exception as exc:  # noqa: BLE001
                    return TurnResult(
                        ok=False,
                        speech=routed["speech"],
                        display=routed["display"],
                        actions=actions,
                        action_results=[],
                        silent=False,
                        validation_error=f"dispatch:{exc}",
                        assembly_meta=assembly_meta,
                        compaction=compaction,
                        data_class=provider_data_class,
                        outgoing_messages=outgoing,
                    )
                for r in action_results:
                    self.memory.ops.record_result(r)

                # If model already provided speech with action, do not force second round
                if routed["speech"] or routed["display"]:
                    break
                follow = maybe_needs_followup_inference(action_results)
                if follow and rounds < self.max_inference_rounds:
                    verified = follow
                    continue
                # Action-only without speech: store verified summary into history
                if follow:
                    self.memory.conversation.add_verified_result(follow[:500])
                break
            break

        routed = route_outputs(last_validated)
        self.memory.conversation.add_assistant(
            speech=routed["speech"], display=routed["display"]
        )
        return TurnResult(
            ok=True,
            speech=routed["speech"],
            display=routed["display"],
            actions=list(routed["actions"]),
            action_results=action_results,
            silent=bool(routed["silent"]),
            assembly_meta=assembly_meta,
            compaction=compaction,
            measured_usage=measured_usage,
            data_class=provider_data_class,
            outgoing_messages=outgoing,
        )


def example_ollama_payload(messages: list[dict[str, str]], schema: dict[str, Any]) -> dict[str, Any]:
    """Document the intended /api/chat body (not sent in offline phase)."""
    return {
        "model": "qwen3.5:9b",
        "messages": messages,
        "stream": False,
        "format": schema,
        "options": {"temperature": 0, "think": False},
        "note": "example_only_not_sent",
    }
