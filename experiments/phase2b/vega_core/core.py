"""VEGA Core turn orchestrator (experimental)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from assemble import (
    Budget,
    OversizedRequestError,
    assemble_ollama_messages,
    check_request_fits,
    compact_conversation,
    est_tokens,
    load_schema,
    load_system_prompt,
)
from dispatch import (
    DispatchError,
    any_operation_failed,
    dispatch_actions,
    maybe_needs_followup_inference,
)
from memory import MemoryBundle
from validate import parse_and_validate, route_outputs

ROOT = Path(__file__).resolve().parent

# Provider returns raw JSON text, or a dict with content + optional usage.
ResponseProvider = Callable[[list[dict[str, str]], dict[str, Any]], Any]
EventCallback = Callable[[str, dict[str, Any]], None]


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
    published: bool = False
    model_valid: bool | None = None
    operation_success: bool | None = None
    ack_speech: str | None = None
    raw_model_content: str | None = None
    parsed_json: Any = None
    validated_json: dict[str, Any] | None = None
    inference_rounds: list[dict[str, Any]] = field(default_factory=list)
    inference_options: dict[str, Any] | None = None


@dataclass
class VegaCore:
    memory: MemoryBundle = field(default_factory=MemoryBundle)
    budget: Budget = field(default_factory=Budget)
    root: Path = ROOT
    cancel_requested: bool = False
    # Host-owned only. Model output never grants execution permission.
    execute_allowed: bool = False
    system_status_collector: Callable[[], dict[str, Any]] | None = None
    max_inference_rounds: int = 2  # 1 propose + optional response-only follow-up
    # Minimal MQ/TTS-compatible surface: ("ack"|"final"|"failure"|"canceled", payload)
    on_event: EventCallback | None = None

    def __post_init__(self) -> None:
        self.system_prompt = load_system_prompt(self.root)
        self.schema = load_schema(self.root, response_only=False)
        self.schema_only = load_schema(self.root, response_only=True)
        self.schema_chars = len(json.dumps(self.schema, ensure_ascii=False))
        self.schema_only_chars = len(json.dumps(self.schema_only, ensure_ascii=False))

    def _emit(self, kind: str, payload: dict[str, Any]) -> None:
        if self.on_event is not None:
            self.on_event(kind, payload)

    def _canceled_result(self, *, data_class: str, assembly_meta: dict | None = None) -> TurnResult:
        return TurnResult(
            ok=False,
            speech=None,
            display=None,
            actions=[],
            action_results=[],
            silent=True,
            validation_error="canceled",
            assembly_meta=assembly_meta or {},
            data_class=data_class,
            published=False,
            model_valid=None,
            operation_success=None,
        )

    def _ensure_not_canceled(self, *, data_class: str, assembly_meta: dict | None = None) -> TurnResult | None:
        if self.cancel_requested:
            self._emit("canceled", {"reason": "cancel_requested"})
            return self._canceled_result(data_class=data_class, assembly_meta=assembly_meta)
        return None

    def _compact_if_needed(
        self,
        *,
        ambient_chars: int = 0,
        current_chars: int = 0,
        verified_chars: int = 0,
        schema_chars: int | None = None,
    ) -> dict[str, Any] | None:
        sc = self.schema_chars if schema_chars is None else schema_chars
        kept, info = compact_conversation(
            self.memory.conversation.messages,
            budget=self.budget,
            system_chars=len(self.system_prompt),
            schema_chars=sc,
            ambient_chars=ambient_chars,
            current_chars=current_chars,
            verified_chars=verified_chars,
        )
        if info is not None:
            self.memory.conversation.messages = kept
        return info

    def _unwrap_provider(self, raw: Any) -> tuple[str, dict[str, Any] | None]:
        if isinstance(raw, dict):
            content = str(raw.get("content") or raw.get("raw_content") or "")
            usage = raw.get("usage")
            if isinstance(usage, dict):
                kept = {
                    "prompt_eval_count": usage.get("prompt_eval_count"),
                    "eval_count": usage.get("eval_count"),
                }
                for key in (
                    "prompt_eval_duration",
                    "eval_duration",
                    "load_duration",
                    "total_duration",
                ):
                    if key in usage and usage.get(key) is not None:
                        kept[key] = usage.get(key)
                return content, kept
            return content, None
        return str(raw), None

    def turn(
        self,
        user_text: str,
        *,
        provider: ResponseProvider,
        provider_data_class: str = "fixture_response",
        pack_ambient: bool = True,
    ) -> TurnResult:
        """One user turn. Provider returns raw JSON text (no live call required)."""
        early = self._ensure_not_canceled(data_class=provider_data_class)
        if early is not None:
            return early

        self.memory.ambient.advance(1.0)

        ambient_preview = self.memory.ambient.pack_recent() if pack_ambient else ""
        current_chars = len((user_text or "").strip())
        ambient_chars = len(ambient_preview)

        try:
            check_request_fits(
                budget=self.budget,
                system_chars=len(self.system_prompt),
                schema_chars=self.schema_chars,
                current_chars=current_chars,
                ambient_chars=ambient_chars,
            )
        except OversizedRequestError as exc:
            return TurnResult(
                ok=False,
                speech=None,
                display=None,
                actions=[],
                action_results=[],
                silent=True,
                validation_error=f"oversized_request:{exc}",
                data_class=provider_data_class,
                published=False,
            )

        compaction = self._compact_if_needed(
            ambient_chars=ambient_chars,
            current_chars=current_chars,
        )

        rounds = 0
        verified: str | None = None
        last_validated: dict[str, Any] = {}
        got_validated = False
        action_results: list[dict[str, Any]] = []
        actions_proposed: list[dict[str, str]] = []
        assembly_meta: dict[str, Any] = {}
        outgoing: list[dict[str, str]] = []
        measured_usage: dict[str, Any] | None = None
        ack_speech: str | None = None
        dispatched_ops: set[str] = set()
        final_speech: str | None = None
        final_display: str | None = None
        published = False
        model_valid: bool | None = None
        operation_success: bool | None = None
        history_user_committed = False
        inference_rounds: list[dict[str, Any]] = []
        last_raw: str | None = None
        last_parsed: Any = None
        last_validated: dict[str, Any] | None = None
        last_options: dict[str, Any] | None = None

        while rounds < self.max_inference_rounds:
            rounds += 1
            response_only = rounds > 1 or verified is not None
            schema = self.schema_only if response_only else self.schema
            schema_chars = self.schema_only_chars if response_only else self.schema_chars

            messages, meta = assemble_ollama_messages(
                self.memory,
                user_text=user_text if rounds == 1 else (
                    "Using only the verified operation result, produce the "
                    "user-facing JSON response. speech/display only. No actions."
                ),
                system_prompt=self.system_prompt,
                verified_result=verified,
                include_ambient=pack_ambient and rounds == 1,
            )
            meta["schema_chars"] = schema_chars
            meta["response_only"] = response_only
            meta["est_tokens_with_schema"] = est_tokens(
                meta["outgoing_content_chars"] + schema_chars
            )
            meta["num_ctx"] = self.budget.num_ctx
            meta["num_predict"] = self.budget.reserve_generation_tokens
            assembly_meta = meta
            outgoing = messages

            early = self._ensure_not_canceled(
                data_class=provider_data_class, assembly_meta=assembly_meta
            )
            if early is not None:
                return early

            raw = provider(
                messages,
                {
                    "format": schema,
                    "round": rounds,
                    "response_only": response_only,
                    "num_ctx": self.budget.num_ctx,
                    "num_predict": self.budget.reserve_generation_tokens,
                },
            )
            content, usage = self._unwrap_provider(raw)
            if usage is not None:
                measured_usage = usage
            last_raw = content
            last_options = {
                "round": rounds,
                "response_only": response_only,
                "num_ctx": self.budget.num_ctx,
                "num_predict": self.budget.reserve_generation_tokens,
                "schema_chars": schema_chars,
            }
            try:
                last_parsed = json.loads(content) if content else None
            except Exception:
                last_parsed = None
            round_rec: dict[str, Any] = {
                "round": rounds,
                "response_only": response_only,
                "outgoing_messages": messages,
                "schema": schema,
                "inference_options": last_options,
                "raw_model_content": content,
                "parsed_json": last_parsed,
                "usage": usage,
                "assembly_meta": meta,
            }

            early = self._ensure_not_canceled(
                data_class=provider_data_class, assembly_meta=assembly_meta
            )
            if early is not None:
                return early

            try:
                validated = parse_and_validate(content, response_only=response_only)
            except Exception as exc:  # noqa: BLE001
                round_rec["validation_error"] = str(exc)
                inference_rounds.append(round_rec)
                return TurnResult(
                    ok=False,
                    speech=None,
                    display=None,
                    actions=[],
                    action_results=action_results,
                    silent=True,
                    validation_error=str(exc),
                    assembly_meta=assembly_meta,
                    compaction=compaction,
                    measured_usage=measured_usage,
                    data_class=provider_data_class,
                    outgoing_messages=outgoing,
                    published=False,
                    model_valid=False,
                    operation_success=operation_success,
                    raw_model_content=last_raw,
                    parsed_json=last_parsed,
                    validated_json=None,
                    inference_rounds=inference_rounds,
                    inference_options=last_options,
                )

            model_valid = True
            got_validated = True
            routed = route_outputs(validated)
            last_validated = validated
            round_rec["validated_json"] = validated
            round_rec["routed"] = {
                "speech": routed.get("speech"),
                "display": routed.get("display"),
                "actions": routed.get("actions"),
            }
            inference_rounds.append(round_rec)

            if response_only:
                # Never dispatch from follow-up round, even if validation somehow leaked.
                if routed["actions"]:
                    return TurnResult(
                        ok=False,
                        speech=None,
                        display=None,
                        actions=list(routed["actions"]),
                        action_results=action_results,
                        silent=True,
                        validation_error="actions_in_response_only_round",
                        assembly_meta=assembly_meta,
                        compaction=compaction,
                        measured_usage=measured_usage,
                        data_class=provider_data_class,
                        outgoing_messages=outgoing,
                        published=False,
                        model_valid=False,
                        operation_success=operation_success,
                        ack_speech=ack_speech,
                    )
                final_speech = routed["speech"]
                final_display = routed["display"]
                break

            actions = list(routed["actions"])
            actions_proposed = actions

            # Defer history commit until we know the turn is publishable.
            if not history_user_committed:
                # Tentative: only commit after we pass cancel + decide outcome
                pass

            if actions:
                early = self._ensure_not_canceled(
                    data_class=provider_data_class, assembly_meta=assembly_meta
                )
                if early is not None:
                    return early

                # Optional acknowledgement only when host will execute.
                # Never publish model success speech before authorization.
                if self.execute_allowed and (routed["speech"] or routed["display"]):
                    ack_speech = routed["speech"] or routed["display"]
                    self._emit(
                        "ack",
                        {
                            "speech": routed["speech"],
                            "display": routed["display"],
                            "actions": actions,
                        },
                    )

                # Deduplicate: never dispatch an operation twice in one turn.
                to_run = [a for a in actions if a["operation"] not in dispatched_ops]
                try:
                    action_results = dispatch_actions(
                        to_run,
                        execute_allowed=self.execute_allowed,
                        cancel_requested=self.cancel_requested,
                        system_status_collector=self.system_status_collector,
                    )
                except DispatchError as exc:
                    if str(exc) == "canceled":
                        return self._canceled_result(
                            data_class=provider_data_class, assembly_meta=assembly_meta
                        )
                    return TurnResult(
                        ok=False,
                        speech=None,
                        display=None,
                        actions=actions,
                        action_results=[],
                        silent=True,
                        validation_error=f"dispatch:{exc}",
                        assembly_meta=assembly_meta,
                        compaction=compaction,
                        measured_usage=measured_usage,
                        data_class=provider_data_class,
                        outgoing_messages=outgoing,
                        published=False,
                        model_valid=True,
                        operation_success=False,
                        ack_speech=ack_speech,
                    )

                for r in action_results:
                    op = r.get("operation")
                    if isinstance(op, str):
                        dispatched_ops.add(op)
                    self.memory.ops.record_result(r)

                if any_operation_failed(action_results):
                    operation_success = False
                    # Never publish unverified success speech (e.g. "Done.").
                    failure_payload = {
                        "action_results": action_results,
                        "rejected_speech": routed["speech"],
                        "rejected_display": routed["display"],
                    }
                    self._emit("failure", failure_payload)
                    early = self._ensure_not_canceled(
                        data_class=provider_data_class, assembly_meta=assembly_meta
                    )
                    if early is not None:
                        return early
                    # Keep the user request. Operational failure stays in ops
                    # diagnostics and is not written as assistant dialogue.
                    self.memory.conversation.add_user(user_text)
                    self.memory.ops.record_result(
                        {
                            "kind": "operation_failure",
                            "error": action_results[0].get("error")
                            or action_results[0].get("status")
                            or "operation_failed",
                        }
                    )
                    return TurnResult(
                        ok=False,
                        speech=None,
                        display=None,
                        actions=actions,
                        action_results=action_results,
                        silent=True,
                        validation_error="operation_not_successful",
                        assembly_meta=assembly_meta,
                        compaction=compaction,
                        measured_usage=measured_usage,
                        data_class=provider_data_class,
                        outgoing_messages=outgoing,
                        published=False,
                        model_valid=True,
                        operation_success=False,
                        ack_speech=ack_speech,
                        raw_model_content=last_raw,
                        parsed_json=last_parsed,
                        validated_json=last_validated,
                        inference_rounds=inference_rounds,
                        inference_options=last_options,
                    )

                operation_success = True
                follow = maybe_needs_followup_inference(action_results)
                if follow and rounds < self.max_inference_rounds:
                    verified = follow
                    continue
                # Action succeeded but no follow-up room: keep verified marker only
                if follow:
                    final_speech = None
                    final_display = None
                    verified = follow
                else:
                    final_speech = routed["speech"]
                    final_display = routed["display"]
                break

            # No actions: conversational response
            final_speech = routed["speech"]
            final_display = routed["display"]
            operation_success = None
            break

        early = self._ensure_not_canceled(
            data_class=provider_data_class, assembly_meta=assembly_meta
        )
        if early is not None:
            return early

        # Valid silent JSON {} must not be treated as empty_turn (dict is falsy).
        if not got_validated and not action_results:
            return TurnResult(
                ok=False,
                speech=None,
                display=None,
                actions=[],
                action_results=[],
                silent=True,
                validation_error="empty_turn",
                assembly_meta=assembly_meta,
                compaction=compaction,
                measured_usage=measured_usage,
                data_class=provider_data_class,
                outgoing_messages=outgoing,
                published=False,
            )

        # Commit conversation only after cancel checks and verified outcomes.
        self.memory.conversation.add_user(user_text)
        history_user_committed = True

        if verified and final_speech is None and final_display is None:
            # Store verified blob; no fabricated success speech
            self.memory.conversation.add_verified_result(verified[:500])
            silent = True
        else:
            op_only = bool(actions_proposed) and final_speech is None and final_display is None
            silent = final_speech is None and final_display is None and not actions_proposed
            self.memory.conversation.add_assistant(
                speech=final_speech,
                display=final_display,
                silent=silent and not op_only,
                operation_only=op_only,
            )

        if final_speech is not None or final_display is not None:
            self._emit(
                "final",
                {
                    "speech": final_speech,
                    "display": final_display,
                    "action_results": action_results,
                },
            )
            published = True

        return TurnResult(
            ok=True,
            speech=final_speech,
            display=final_display if final_display is not None else final_speech,
            actions=actions_proposed,
            action_results=action_results,
            silent=bool(final_speech is None and final_display is None and not actions_proposed),
            assembly_meta=assembly_meta,
            compaction=compaction,
            measured_usage=measured_usage,
            data_class=provider_data_class,
            outgoing_messages=outgoing,
            published=published,
            model_valid=model_valid,
            operation_success=operation_success,
            ack_speech=ack_speech,
            raw_model_content=last_raw,
            parsed_json=last_parsed,
            validated_json=last_validated,
            inference_rounds=inference_rounds,
            inference_options=last_options,
        )


def example_ollama_payload(
    messages: list[dict[str, str]],
    schema: dict[str, Any],
    *,
    num_ctx: int = 32768,
    num_predict: int = 2048,
) -> dict[str, Any]:
    """Document the intended /api/chat body (not sent in offline phase)."""
    from ollama_client import build_chat_body

    body = build_chat_body(
        messages,
        schema=schema,
        num_ctx=num_ctx,
        num_predict=num_predict,
    )
    body["note"] = "example_only_not_sent"
    return body
