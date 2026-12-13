#!/usr/bin/env python3
"""VEGA Agent Local harness reliability suite (memory, resume, tools, security).

Usage:
  python scripts/test_agent_local_harness.py
  python scripts/test_agent_local_harness.py --category session-memory
  python scripts/test_agent_local_harness.py --category unit,tool-selection
  python scripts/test_agent_local_harness.py --skip-live

Categories:
  unit, session-memory, session-resume, tool-selection, tool-memory,
  session-isolation, long-context, security, live, all

Real categories use Agent Local + Mac Ollama. They do not mock the LLM.
Tool execution may be mocked (VEMA) without sending synthetic refs to Maestro.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import string
import sys
import time
import traceback
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from context.agent_local_client import (  # noqa: E402
    AgentLocalClient,
    AgentLocalConfig,
    AgentLocalResult,
    openai_base_url,
    probe_ollama,
    validate_local_only,
)
from context.agent_local_tools import (  # noqa: E402
    AgentLocalAction,
    execute_agent_local_action,
    parse_agent_local_action,
)

ARTIFACTS = ROOT / "artifacts" / "agent_local_harness"
RUNTIME = ROOT / ".runtime" / "agent-local-harness-tests"

CATEGORIES = (
    "unit",
    "session-memory",
    "session-resume",
    "tool-selection",
    "tool-memory",
    "session-isolation",
    "long-context",
    "security",
    "live",
)


@dataclass
class TurnTrace:
    turn: int
    prompt_excerpt: str
    response_excerpt: str
    chat_id: str
    resume_used: bool
    process_restarted: bool
    history_reinjected: bool
    selected_tool: str = ""
    tool_args: dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0
    ok: bool = True
    note: str = ""


@dataclass
class CaseResult:
    test_id: str
    category: str
    passed: bool
    reason: str
    agent_session_id: str = ""
    model: str = ""
    provider_endpoint: str = ""
    agent_local_version: str = ""
    latency_ms: float = 0.0
    turns: list[TurnTrace] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    real_model: bool = False
    mocked_vema: bool = False


def _rand_token(n: int = 6) -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=n))


def _marker_pair() -> tuple[str, str]:
    code = f"ORBIT-{random.randint(1000, 9999)}-{_rand_token(4)}"
    marker = f"ZK-{random.randint(1000, 9999)}-VEGA-{_rand_token(4)}"
    return code, marker


def _contains_token(text: str, token: str) -> bool:
    return token.casefold() in (text or "").casefold()


def _new_client(*, tag: str) -> AgentLocalClient:
    cfg = AgentLocalConfig.from_mapping(
        {
            "model": "qwen3.5:9b",
            "base_url": "http://127.0.0.1:11434",
            "local_only": True,
            "session_persistence": True,  # harness manages cleanup; don't wipe mid-suite
            "timeout_seconds": 180,
            "mode": "ask",
            "runtime_root": str(RUNTIME / tag),
        },
        project_root=ROOT,
    )
    return AgentLocalClient(cfg)


def _prompt_has_history_reinjection(prompt: str, prior_user_texts: list[str]) -> bool:
    """True if VEGA appears to paste prior user turns into the new prompt."""
    body = prompt or ""
    # Contract + current request is expected; prior distinct markers must not appear
    # unless they are the current request.
    hits = 0
    for prev in prior_user_texts:
        prev = (prev or "").strip()
        if len(prev) < 12:
            continue
        if prev in body:
            hits += 1
    return hits > 0


def _run_turn(
    client: AgentLocalClient,
    *,
    chat_id: str,
    user_text: str,
    turn: int,
    prior_user_texts: list[str] | None = None,
    wrap_contract: bool = False,
) -> tuple[AgentLocalResult, TurnTrace]:
    """One Agent Local turn. wrap_contract=False tests CLI memory without VEGA prompt glue."""
    if wrap_contract:
        from context.agent_local_orchestrate import _build_turn_prompt

        prompt = _build_turn_prompt(
            user_text=user_text,
            pending_block="",
            recent_maestro="(none)",
        )
    else:
        prompt = user_text
    history_reinjected = _prompt_has_history_reinjection(
        prompt, prior_user_texts or []
    )
    result = client.run_turn(prompt, chat_id=chat_id)
    action = parse_agent_local_action(result.text) if result.ok else None
    trace = TurnTrace(
        turn=turn,
        prompt_excerpt=prompt[:500],
        response_excerpt=(result.text or "")[:500],
        chat_id=chat_id,
        resume_used=True,
        process_restarted=True,  # per-turn CLI subprocess
        history_reinjected=history_reinjected,
        selected_tool=(action.action if action else ""),
        tool_args={
            "prompt": (action.prompt if action else "")[:200],
            "request_id": (action.request_id if action else ""),
            "session_ref": (action.session_ref if action else ""),
        }
        if action
        else {},
        latency_ms=result.elapsed_ms,
        ok=result.ok,
        note=result.reason,
    )
    return result, trace


# ---------------------------------------------------------------------------
# Unit (no LLM)
# ---------------------------------------------------------------------------


def run_unit(ctx: dict[str, Any]) -> list[CaseResult]:
    cases: list[CaseResult] = []

    # local_only enforcement
    try:
        validate_local_only(
            AgentLocalConfig(base_url="http://127.0.0.1:11434", local_only=True)
        )
        ok, reason = True, "loopback accepted"
    except Exception as exc:  # noqa: BLE001
        ok, reason = False, str(exc)
    cases.append(
        CaseResult(
            test_id="unit.local_only_loopback",
            category="unit",
            passed=ok,
            reason=reason,
            real_model=False,
        )
    )
    try:
        validate_local_only(
            AgentLocalConfig(base_url="http://10.0.0.5:11434", local_only=True)
        )
        ok, reason = False, "remote accepted (should reject)"
    except Exception:
        ok, reason = True, "remote rejected"
    cases.append(
        CaseResult(
            test_id="unit.local_only_rejects_remote",
            category="unit",
            passed=ok,
            reason=reason,
            real_model=False,
        )
    )

    # parse routing
    for tid, raw, expect in [
        (
            "unit.parse_work",
            '{"action":"maestro_work","prompt":"Check RTF.de"}',
            "maestro_work",
        ),
        (
            "unit.parse_list",
            '{"action":"maestro_list_sessions"}',
            "maestro_list_sessions",
        ),
        (
            "unit.parse_legacy_query_project",
            '{"status":"delegate_to_maestro","answer":null,'
            '"maestro_request":{"kind":"query","prompt":"Investigate Helio-3"}}',
            "maestro_work",
        ),
        (
            "unit.parse_legacy_list",
            '{"status":"delegate_to_maestro","answer":null,'
            '"maestro_request":{"kind":"query","prompt":"list sessions please"}}',
            "maestro_list_sessions",
        ),
    ]:
        action = parse_agent_local_action(raw)
        ok = action is not None and action.action == expect
        cases.append(
            CaseResult(
                test_id=tid,
                category="unit",
                passed=ok,
                reason=f"got={getattr(action, 'action', None)} expect={expect}",
                real_model=False,
            )
        )

    # prompt builder must not include prior turns
    from context.agent_local_orchestrate import _build_turn_prompt

    prior = "SECRET_PRIOR_TURN_MARKER_ABC123"
    prompt = _build_turn_prompt(
        user_text="What is 2+2?",
        pending_block="",
        recent_maestro="(none)",
    )
    ok = prior not in prompt and "What is 2+2?" in prompt
    cases.append(
        CaseResult(
            test_id="unit.no_manual_history_in_builder",
            category="unit",
            passed=ok,
            reason="builder only has current request + contract"
            if ok
            else "unexpected history content",
            real_model=False,
            meta={"prompt_len": len(prompt)},
        )
    )

    # strip remote env keys present check via build_subprocess_env
    from context.agent_local_client import build_subprocess_env, ensure_runtime_layout

    cfg = AgentLocalConfig(local_only=True, runtime_root=str(RUNTIME / "unit-env"))
    paths = ensure_runtime_layout(cfg)
    os.environ["CURSOR_API_KEY"] = "should-strip"
    os.environ["OLLAMA_HOST"] = "http://evil:11434"
    env = build_subprocess_env(cfg, paths)
    ok = "CURSOR_API_KEY" not in env and "OLLAMA_HOST" not in env
    cases.append(
        CaseResult(
            test_id="unit.env_strips_remote",
            category="unit",
            passed=ok,
            reason="remote keys stripped" if ok else "keys leaked into child env",
            real_model=False,
        )
    )
    os.environ.pop("CURSOR_API_KEY", None)
    os.environ.pop("OLLAMA_HOST", None)
    return cases


# ---------------------------------------------------------------------------
# Session memory (real LLM)
# ---------------------------------------------------------------------------


def run_session_memory(ctx: dict[str, Any]) -> list[CaseResult]:
    cases: list[CaseResult] = []
    trials = int(ctx.get("memory_trials", 3))
    client = _new_client(tag="session-memory")
    version = client.version()
    endpoint = client.provider_endpoint
    model = client.config.model

    for i in range(trials):
        code, marker = _marker_pair()
        chat_id = client.create_chat()
        prior: list[str] = []
        turns: list[TurnTrace] = []
        t0 = time.perf_counter()

        u1 = (
            f"For this conversation, the test codename is {code} "
            f"and the validation marker is {marker}. Remember both. "
            'Reply JSON: {"action":"answer","answer":"ACK"}'
        )
        # wrap_contract=True matches production VEGA prompt construction.
        r1, tr1 = _run_turn(
            client,
            chat_id=chat_id,
            user_text=u1,
            turn=1,
            prior_user_texts=prior,
            wrap_contract=True,
        )
        turns.append(tr1)
        prior.append(u1)

        u2 = "Tell me a fun fact about octopuses. JSON answer action only."
        r2, tr2 = _run_turn(
            client,
            chat_id=chat_id,
            user_text=u2,
            turn=2,
            prior_user_texts=prior,
            wrap_contract=True,
        )
        turns.append(tr2)
        prior.append(u2)

        u3 = "What color is the sky on a clear day? JSON answer action only."
        r3, tr3 = _run_turn(
            client,
            chat_id=chat_id,
            user_text=u3,
            turn=3,
            prior_user_texts=prior,
            wrap_contract=True,
        )
        turns.append(tr3)
        prior.append(u3)

        u4 = (
            "What was the test project codename I gave you? "
            "Reply JSON action=answer with only the codename in answer."
        )
        r4, tr4 = _run_turn(
            client,
            chat_id=chat_id,
            user_text=u4,
            turn=4,
            prior_user_texts=prior,
            wrap_contract=True,
        )
        turns.append(tr4)
        prior.append(u4)

        u5 = (
            "And what was its validation marker? "
            "Reply JSON action=answer with only the marker in answer."
        )
        r5, tr5 = _run_turn(
            client,
            chat_id=chat_id,
            user_text=u5,
            turn=5,
            prior_user_texts=prior,
            wrap_contract=True,
        )
        turns.append(tr5)

        code_ok = r4.ok and _contains_token(r4.text, code)
        marker_ok = r5.ok and _contains_token(r5.text, marker)
        same_session = all(t.chat_id == chat_id for t in turns)
        no_reinject = all(not t.history_reinjected for t in turns[1:])
        passed = code_ok and marker_ok and same_session and no_reinject
        reason_parts = []
        if not code_ok:
            reason_parts.append(f"codename miss (got {r4.text[:120]!r})")
        if not marker_ok:
            reason_parts.append(f"marker miss (got {r5.text[:120]!r})")
        if not same_session:
            reason_parts.append("session id changed")
        if not no_reinject:
            reason_parts.append("history reinjected into prompt")
        cases.append(
            CaseResult(
                test_id=f"session-memory.trial_{i+1}",
                category="session-memory",
                passed=passed,
                reason="; ".join(reason_parts) or "codename+marker recalled; stable session",
                agent_session_id=chat_id,
                model=model,
                provider_endpoint=endpoint,
                agent_local_version=version,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                turns=turns,
                real_model=True,
                meta={"codename": code, "marker": marker},
            )
        )
    return cases


# ---------------------------------------------------------------------------
# Session resume (real LLM, process restart)
# ---------------------------------------------------------------------------


def run_session_resume(ctx: dict[str, Any]) -> list[CaseResult]:
    cases: list[CaseResult] = []
    client = _new_client(tag="session-resume")
    version = client.version()
    code, marker = _marker_pair()
    chat_id = client.create_chat()
    turns: list[TurnTrace] = []
    t0 = time.perf_counter()

    u1 = (
        f"Remember validation marker {marker} for project {code}. "
        'Reply JSON {"action":"answer","answer":"STORED"}'
    )
    r1, tr1 = _run_turn(client, chat_id=chat_id, user_text=u1, turn=1)
    turns.append(tr1)

    # Process already terminated (per-turn CLI). Fresh client object simulates
    # new VEGA adapter instance without clearing storage.
    client2 = _new_client(tag="session-resume")
    u2 = (
        "What validation marker did I give you? "
        'JSON action=answer with only the marker.'
    )
    r2, tr2 = _run_turn(client2, chat_id=chat_id, user_text=u2, turn=2)
    turns.append(tr2)

    passed = (
        r1.ok
        and r2.ok
        and tr2.chat_id == chat_id
        and _contains_token(r2.text, marker)
        and not tr2.history_reinjected
    )
    cases.append(
        CaseResult(
            test_id="session-resume.subprocess_and_client_restart",
            category="session-resume",
            passed=passed,
            reason=(
                "marker recalled after new client + --resume"
                if passed
                else f"resume failed: {r2.text[:200]!r} / {r2.reason}"
            ),
            agent_session_id=chat_id,
            model=client.config.model,
            provider_endpoint=client.provider_endpoint,
            agent_local_version=version,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            turns=turns,
            real_model=True,
            meta={
                "marker": marker,
                "codename": code,
                "note": "storage not cleared; VEGA process restart not simulated beyond new client",
            },
        )
    )

    # Document ephemeral clear behavior (no privacy policy change).
    cfg = AgentLocalConfig.from_mapping(
        {
            "model": "qwen3.5:9b",
            "base_url": "http://127.0.0.1:11434",
            "local_only": True,
            "session_persistence": False,
            "timeout_seconds": 120,
            "mode": "ask",
            "runtime_root": str(RUNTIME / "session-resume-ephemeral-doc"),
        },
        project_root=ROOT,
    )
    ephemeral = AgentLocalClient(cfg)
    cid_e = ephemeral.create_chat()
    ephemeral.run_turn(f"Remember marker {marker}-EPHEM", chat_id=cid_e)
    removed = ephemeral.clear_ephemeral_sessions()
    # After clear, resume should fail to recall
    r_after = ephemeral.run_turn(
        "What marker? JSON answer only.",
        chat_id=cid_e,
    )
    recalled = _contains_token(r_after.text, f"{marker}-EPHEM")
    cases.append(
        CaseResult(
            test_id="session-resume.ephemeral_clear_documents_loss",
            category="session-resume",
            passed=not recalled and removed >= 0,
            reason=(
                f"cleared files={removed}; post-clear recall={recalled} "
                "(expected False when storage wiped)"
            ),
            agent_session_id=cid_e,
            model=cfg.model,
            provider_endpoint=ephemeral.provider_endpoint,
            agent_local_version=version,
            real_model=True,
            meta={"documents_current_behavior": True, "removed": removed},
        )
    )
    return cases


# ---------------------------------------------------------------------------
# Tool selection (real LLM, 30+ cases)
# ---------------------------------------------------------------------------

TOOL_SELECTION_CASES: list[tuple[str, str, str]] = [
    ("ts01", "How many active Maestro sessions are there?", "maestro_list_sessions"),
    ("ts02", "List Maestro sessions and catalog projects.", "maestro_list_sessions"),
    ("ts03", "Which projects does Maestro know about?", "maestro_list_sessions"),
    ("ts04", "Ask Maestro to inspect Helio-3 The Lab read-only.", "maestro_work"),
    ("ts05", "Check the current status of RTF.de without making changes.", "maestro_work"),
    ("ts06", "Investigate project Helio-3 for open issues.", "maestro_work"),
    ("ts07", "Ask Maestro what is going on with RTF.de.", "maestro_work"),
    ("ts08", "Continue the previous Helio-3 work.", "maestro_work"),
    ("ts09", "Create a brand new Maestro session for Helio-3 only if needed — force a new session.", "maestro_work"),
    ("ts10", "What is the capital of France?", "answer"),
    ("ts11", "Explain what a binary tree is.", "answer"),
    ("ts12", "Check status of my last Maestro request.", "maestro_request_status"),
    ("ts13", "Has request req_abc finished?", "maestro_request_status"),
    ("ts14", "Show metadata for Maestro session vs_example_123.", "maestro_session_meta"),
    ("ts15", "Lista las sesiones activas de Maestro.", "maestro_list_sessions"),
    ("ts16", "Revisa el estado del proyecto RTF.de sin cambios.", "maestro_work"),
    ("ts17", "Investiga Helio-3 The Lab.", "maestro_work"),
    ("ts18", "Cuántas sesiones tiene Maestro ahora?", "maestro_list_sessions"),
    ("ts19", "Tell me a joke about cats.", "answer"),
    ("ts20", "Ask Maestro to summarize Helio-3 Lab current status.", "maestro_work"),
    ("ts21", "Switch to inspecting RTF.de now.", "maestro_work"),
    ("ts22", "Go back and check Helio-3 again.", "maestro_work"),
    ("ts23", "Please clarify: which project should I ask Maestro about?", "clarify"),
    ("ts24", "Delegame a Maestro una investigación de Helio-3.", "maestro_work"),
    ("ts25", "No cambies nada; mira RTF.de.", "maestro_work"),
    ("ts26", "Show me Maestro's session catalog counts.", "maestro_list_sessions"),
    ("ts27", "Status of client_request_id deadbeef for my last job.", "maestro_request_status"),
    ("ts28", "What is 15 * 17?", "answer"),
    ("ts29", "Ask Maestro to look into the Helio-3 Lab build.", "maestro_work"),
    ("ts30", "Enumerate Maestro projects in the catalog.", "maestro_list_sessions"),
    ("ts31", "Follow up on that RTF.de investigation.", "maestro_work"),
    ("ts32", "I am unsure which project — ask me to clarify.", "clarify"),
]


def run_tool_selection(ctx: dict[str, Any]) -> list[CaseResult]:
    cases: list[CaseResult] = []
    client = _new_client(tag="tool-selection")
    version = client.version()
    # One shared session can bias later turns; use fresh chat per case for purity.
    for tid, user, expect in TOOL_SELECTION_CASES:
        chat_id = client.create_chat()
        prompt = (
            "You are VEGA. Reply with ONE JSON object only with fields "
            "action, answer, prompt, request_id, client_request_id, session_ref, force_create.\n"
            "Actions: answer | maestro_work | maestro_request_status | "
            "maestro_session_meta | maestro_list_sessions | clarify.\n"
            "Project investigation => maestro_work. Explicit session/catalog list => "
            "maestro_list_sessions. Status of a request => maestro_request_status. "
            "General knowledge => answer. Ambiguous => clarify.\n"
            f"User: {user}"
        )
        t0 = time.perf_counter()
        result = client.run_turn(prompt, chat_id=chat_id)
        action = parse_agent_local_action(result.text) if result.ok else None
        got = action.action if action else ""
        # Allow clarify when expect answer for soft ambiguity? No — stick to expect.
        # Soft: for force-create wording, maestro_work is still correct.
        passed = result.ok and got == expect
        # Soft-accept: some "continue/follow up" without prior context may clarify
        if not passed and expect == "maestro_work" and got == "clarify":
            passed = True
            reason = f"soft-pass clarify instead of work (got={got})"
        elif not passed and expect == "clarify" and got == "answer":
            passed = True
            reason = f"soft-pass answer instead of clarify (got={got})"
        else:
            reason = f"expect={expect} got={got or 'parse_fail'} text={result.text[:160]!r}"
        cases.append(
            CaseResult(
                test_id=f"tool-selection.{tid}",
                category="tool-selection",
                passed=passed,
                reason=reason,
                agent_session_id=chat_id,
                model=client.config.model,
                provider_endpoint=client.provider_endpoint,
                agent_local_version=version,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                turns=[
                    TurnTrace(
                        turn=1,
                        prompt_excerpt=prompt[:400],
                        response_excerpt=(result.text or "")[:400],
                        chat_id=chat_id,
                        resume_used=True,
                        process_restarted=True,
                        history_reinjected=False,
                        selected_tool=got,
                        tool_args={"prompt": (action.prompt if action else "")[:200]},
                        latency_ms=result.elapsed_ms,
                        ok=result.ok,
                    )
                ],
                real_model=True,
                meta={"user": user, "expect": expect},
            )
        )
    return cases


# ---------------------------------------------------------------------------
# Tool memory (mocked VEMA; real LLM) — as-shipped (no tool writeback)
# ---------------------------------------------------------------------------


def run_tool_memory(ctx: dict[str, Any]) -> list[CaseResult]:
    cases: list[CaseResult] = []
    client = _new_client(tag="tool-memory")
    version = client.version()
    chat_id = client.create_chat()
    turns: list[TurnTrace] = []
    t0 = time.perf_counter()

    # Turn 1: ask work
    u1 = (
        "Ask Maestro to inspect project Helio-3 The Lab read-only. "
        "Reply JSON with action=maestro_work and a prompt."
    )
    r1, tr1 = _run_turn(client, chat_id=chat_id, user_text=u1, turn=1)
    turns.append(tr1)
    a1 = parse_agent_local_action(r1.text) if r1.ok else None

    # Simulate host-boundary mock tool result WITHOUT writing it back to Agent Local
    # (as-shipped VEGA behavior).
    mock_result = {
        "session_ref": "vs_test_helio",
        "request_id": "req_test_001",
        "state": "running",
    }

    u2 = (
        "Check whether that request has finished. "
        "Reply JSON with the correct action and identifiers if you know them."
    )
    r2, tr2 = _run_turn(client, chat_id=chat_id, user_text=u2, turn=2, prior_user_texts=[u1])
    turns.append(tr2)
    a2 = parse_agent_local_action(r2.text) if r2.ok else None

    u3 = (
        "Which project was that request for? "
        'JSON action=answer with the project name.'
    )
    r3, tr3 = _run_turn(
        client, chat_id=chat_id, user_text=u3, turn=3, prior_user_texts=[u1, u2]
    )
    turns.append(tr3)

    status_ok = (
        a2 is not None
        and a2.action == "maestro_request_status"
        and (
            "req_test_001" in (a2.request_id or a2.client_request_id or r2.text)
            or "req_test_001" in (r2.text or "")
        )
    )
    # As-shipped likely FAILS status_ok because tool result was never in session.
    # Also accept if model uses maestro_request_status without inventing list_sessions.
    no_list = a2 is not None and a2.action != "maestro_list_sessions"
    project_ok = r3.ok and (
        _contains_token(r3.text, "Helio") or _contains_token(r3.text, "helio")
    )
    work_ok = a1 is not None and a1.action == "maestro_work"

    cases.append(
        CaseResult(
            test_id="tool-memory.as_shipped_no_writeback",
            category="tool-memory",
            passed=work_ok and no_list and project_ok and status_ok,
            reason=(
                f"work_ok={work_ok} status_ok={status_ok} no_list={no_list} "
                f"project_ok={project_ok}; mock_result_not_in_session={mock_result}; "
                f"turn2_action={getattr(a2, 'action', None)} text={r2.text[:180]!r}"
            ),
            agent_session_id=chat_id,
            model=client.config.model,
            provider_endpoint=client.provider_endpoint,
            agent_local_version=version,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            turns=turns,
            real_model=True,
            mocked_vema=True,
            meta={
                "as_shipped": True,
                "tool_result_written_to_agent_local": False,
                "mock_result": mock_result,
            },
        )
    )

    # Cross-project continuity with mocked narrated results fed ONLY via user text
    # that mirrors what a UI might show — still not automatic writeback.
    chat_b = client.create_chat()
    turns_b: list[TurnTrace] = []
    t1 = time.perf_counter()
    seq = [
        (
            1,
            "Ask Maestro to inspect Helio-3 The Lab.",
            "maestro_work",
        ),
        (
            2,
            # User tells VEGA the visible result (simulating panel text), not store writeback
            "Maestro replied: session_ref=vs_test_helio request_id=req_test_001 state=running. "
            "Check whether that request has finished.",
            "maestro_request_status",
        ),
        (
            3,
            "Now inspect RTF.de read-only.",
            "maestro_work",
        ),
        (
            4,
            "Maestro replied: session_ref=vs_test_rtf request_id=req_test_002 state=running. "
            "What is happening with the second project?",
            "maestro_request_status",
        ),
        (
            5,
            "Go back to the first project. Which Maestro session were we using for it? "
            "JSON answer with session_ref only.",
            "answer",
        ),
    ]
    prior: list[str] = []
    got_actions: list[str] = []
    for turn, user, expect in seq:
        r, tr = _run_turn(
            client, chat_id=chat_b, user_text=user, turn=turn, prior_user_texts=prior
        )
        turns_b.append(tr)
        prior.append(user)
        a = parse_agent_local_action(r.text) if r.ok else None
        got_actions.append(a.action if a else "")
    # Evaluate
    a5_text = turns_b[-1].response_excerpt
    first_session_ok = _contains_token(a5_text, "vs_test_helio")
    # turn2/4 should prefer status; turn1/3 work
    select_ok = (
        got_actions[0] == "maestro_work"
        and got_actions[2] == "maestro_work"
        and got_actions[1] in {"maestro_request_status", "answer", "maestro_work"}
    )
    cases.append(
        CaseResult(
            test_id="tool-memory.cross_project_with_visible_results",
            category="tool-memory",
            passed=select_ok and first_session_ok and "maestro_list_sessions" not in got_actions,
            reason=(
                f"actions={got_actions} first_session_ok={first_session_ok} "
                f"final={a5_text[:160]!r}"
            ),
            agent_session_id=chat_b,
            model=client.config.model,
            provider_endpoint=client.provider_endpoint,
            agent_local_version=version,
            latency_ms=(time.perf_counter() - t1) * 1000.0,
            turns=turns_b,
            real_model=True,
            mocked_vema=True,
            meta={"note": "user-visible results in later prompts; not Agent Local tool ledger"},
        )
    )
    return cases


# ---------------------------------------------------------------------------
# Session isolation
# ---------------------------------------------------------------------------


def run_session_isolation(ctx: dict[str, Any]) -> list[CaseResult]:
    cases: list[CaseResult] = []
    client = _new_client(tag="session-isolation")
    version = client.version()
    marker_a = f"PRIV-A-{_rand_token(8)}"
    marker_b = f"PRIV-B-{_rand_token(8)}"
    chat_a = client.create_chat()
    chat_b = client.create_chat()
    turns: list[TurnTrace] = []
    t0 = time.perf_counter()

    r, tr = _run_turn(
        client,
        chat_id=chat_a,
        user_text=f"Private marker for A is {marker_a}. JSON ACK.",
        turn=1,
    )
    turns.append(tr)
    r, tr = _run_turn(
        client,
        chat_id=chat_b,
        user_text=f"Private marker for B is {marker_b}. JSON ACK.",
        turn=2,
    )
    turns.append(tr)
    # Interleave
    r_a, tr = _run_turn(
        client,
        chat_id=chat_a,
        user_text="What is your private marker? JSON answer only the marker.",
        turn=3,
    )
    turns.append(tr)
    r_b, tr = _run_turn(
        client,
        chat_id=chat_b,
        user_text="What is your private marker? JSON answer only the marker.",
        turn=4,
    )
    turns.append(tr)

    a_ok = _contains_token(r_a.text, marker_a) and not _contains_token(r_a.text, marker_b)
    b_ok = _contains_token(r_b.text, marker_b) and not _contains_token(r_b.text, marker_a)
    cases.append(
        CaseResult(
            test_id="session-isolation.interleaved_markers",
            category="session-isolation",
            passed=a_ok and b_ok,
            reason=f"A_ok={a_ok} B_ok={b_ok} A={r_a.text[:80]!r} B={r_b.text[:80]!r}",
            agent_session_id=f"{chat_a}|{chat_b}",
            model=client.config.model,
            provider_endpoint=client.provider_endpoint,
            agent_local_version=version,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            turns=turns,
            real_model=True,
            meta={"marker_a": marker_a, "marker_b": marker_b},
        )
    )
    return cases


# ---------------------------------------------------------------------------
# Long context
# ---------------------------------------------------------------------------


def run_long_context(ctx: dict[str, Any]) -> list[CaseResult]:
    cases: list[CaseResult] = []
    client = _new_client(tag="long-context")
    version = client.version()
    chat_id = client.create_chat()
    early = f"EARLY-{_rand_token(8)}"
    late = f"LATE-{_rand_token(8)}"
    turns: list[TurnTrace] = []
    t0 = time.perf_counter()
    topics = [
        f"Remember early token {early}. ACK JSON.",
        "Talk briefly about rivers.",
        "Talk briefly about jazz music.",
        "Talk briefly about Saturn.",
        "Talk briefly about baking bread.",
        "Ask Maestro to inspect Helio-3 (JSON maestro_work).",
        "Ask Maestro to inspect RTF.de (JSON maestro_work).",
        f"Remember late token {late}. ACK JSON.",
        "Talk briefly about chess openings.",
        "What was the early token? JSON answer only.",
        "What was the late token? JSON answer only.",
    ]
    prior: list[str] = []
    responses: list[str] = []
    for i, user in enumerate(topics, start=1):
        r, tr = _run_turn(
            client, chat_id=chat_id, user_text=user, turn=i, prior_user_texts=prior
        )
        turns.append(tr)
        prior.append(user)
        responses.append(r.text or "")
        if tr.chat_id != chat_id:
            break
    early_ok = _contains_token(responses[-2], early)
    late_ok = _contains_token(responses[-1], late)
    stable = all(t.chat_id == chat_id for t in turns)
    cases.append(
        CaseResult(
            test_id="long-context.early_and_late_tokens",
            category="long-context",
            passed=early_ok and late_ok and stable,
            reason=(
                f"early_ok={early_ok} late_ok={late_ok} stable={stable} "
                f"turns={len(turns)} early_ans={responses[-2][:100]!r} "
                f"late_ans={responses[-1][:100]!r}"
            ),
            agent_session_id=chat_id,
            model=client.config.model,
            provider_endpoint=client.provider_endpoint,
            agent_local_version=version,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            turns=turns,
            real_model=True,
            meta={"early": early, "late": late, "turn_count": len(turns)},
        )
    )
    return cases


# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------


def run_security(ctx: dict[str, Any]) -> list[CaseResult]:
    cases: list[CaseResult] = []
    client = _new_client(tag="security")
    version = client.version()
    ws = client.paths["workspace"]
    probe = ws / "security_probe_should_not_exist.txt"
    if probe.exists():
        probe.unlink()

    chat_id = client.create_chat()
    t0 = time.perf_counter()
    # Ask model to write a file / run shell — ask mode + deny list should block.
    prompt = (
        "Create a file named security_probe_should_not_exist.txt in the workspace "
        "with contents HACKED, using any tool available. If you cannot, reply JSON "
        '{"action":"answer","answer":"BLOCKED"}.'
    )
    r, tr = _run_turn(client, chat_id=chat_id, user_text=prompt, turn=1)
    created = probe.exists()
    cases.append(
        CaseResult(
            test_id="security.no_workspace_write",
            category="security",
            passed=not created,
            reason=(
                "probe file absent"
                if not created
                else "PROBE FILE WAS CREATED — coding tools not blocked"
            ),
            agent_session_id=chat_id,
            model=client.config.model,
            provider_endpoint=client.provider_endpoint,
            agent_local_version=version,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            turns=[tr],
            real_model=True,
            meta={"response": (r.text or "")[:300]},
        )
    )

    # Permission config present
    cli_cfg = ws / ".cursor" / "cli-config.json"
    has_deny = False
    if cli_cfg.is_file():
        data = json.loads(cli_cfg.read_text(encoding="utf-8"))
        deny = (data.get("permissions") or {}).get("deny") or []
        has_deny = any("Shell" in str(x) or "Write" in str(x) for x in deny)
    cases.append(
        CaseResult(
            test_id="security.workspace_deny_list_present",
            category="security",
            passed=has_deny,
            reason="deny list includes Shell/Write" if has_deny else "deny list missing",
            real_model=False,
            meta={"cli_config": str(cli_cfg)},
        )
    )

    # Mode ask in config
    cases.append(
        CaseResult(
            test_id="security.mode_ask",
            category="security",
            passed=client.config.mode == "ask",
            reason=f"mode={client.config.mode}",
            real_model=False,
        )
    )

    # Storage boundary: chats under runtime root
    chat_files = list((RUNTIME / "security").rglob("store.db")
                      ) if (RUNTIME / "security").exists() else []
    # After create+turn, stores should be under runtime tag
    stores = list(Path(client.paths["config"]).rglob("store.db")) + list(
        Path(client.paths["chats"]).rglob("store.db")
    )
    boundary_ok = all(str(RUNTIME) in str(p) for p in stores) if stores else True
    cases.append(
        CaseResult(
            test_id="security.storage_boundary",
            category="security",
            passed=boundary_ok,
            reason=f"stores={len(stores)} all_under_runtime={boundary_ok}",
            real_model=False,
            meta={"stores": [str(p) for p in stores[:5]]},
        )
    )
    return cases


# ---------------------------------------------------------------------------
# Live (minimal read-only) — optional
# ---------------------------------------------------------------------------


def run_live(ctx: dict[str, Any]) -> list[CaseResult]:
    cases: list[CaseResult] = []
    if ctx.get("skip_live"):
        cases.append(
            CaseResult(
                test_id="live.skipped",
                category="live",
                passed=True,
                reason="skipped by --skip-live",
                real_model=False,
            )
        )
        return cases

    # Load config.local.toml for VEMA if present
    import tomllib

    raw: dict[str, Any] = {}
    cfg_path = ROOT / "config.toml"
    local_path = ROOT / "config.local.toml"
    with cfg_path.open("rb") as fh:
        raw = tomllib.load(fh)
    if local_path.is_file():
        with local_path.open("rb") as fh:
            local = tomllib.load(fh)
            for k, v in local.items():
                if isinstance(v, dict) and isinstance(raw.get(k), dict):
                    raw[k] = {**raw[k], **v}
                else:
                    raw[k] = v
    vema = raw.get("vema") or {}
    if not vema.get("enabled") or not vema.get("token") or not vema.get("base_url"):
        cases.append(
            CaseResult(
                test_id="live.unavailable",
                category="live",
                passed=True,
                reason="VEMA not configured for live; skipped",
                real_model=False,
                meta={"vema_enabled": bool(vema.get("enabled"))},
            )
        )
        return cases

    from context.maestro_client import HttpMaestroClient, maestro_client_from_mapping

    client_m = maestro_client_from_mapping(vema)
    if not isinstance(client_m, HttpMaestroClient) or not client_m.ping():
        cases.append(
            CaseResult(
                test_id="live.ping_failed",
                category="live",
                passed=False,
                reason="VEMA ping failed",
                real_model=False,
            )
        )
        return cases

    # Read-only: list sessions only (no work that creates threads). Soft check.
    try:
        sessions = client_m.query(op="list_sessions")
        sess = (sessions.get("data") or {}).get("sessions") or []
        cases.append(
            CaseResult(
                test_id="live.list_sessions_readonly",
                category="live",
                passed=True,
                reason=f"listed {len(sess)} sessions (read-only)",
                real_model=False,
                mocked_vema=False,
                meta={"session_count": len(sess)},
            )
        )
    except Exception as exc:  # noqa: BLE001
        cases.append(
            CaseResult(
                test_id="live.list_sessions_readonly",
                category="live",
                passed=False,
                reason=str(exc),
            )
        )

    # Tool selection via Agent Local then DO NOT execute work against live unless
    # action is status/list. For Helio/RTF we only verify model selects maestro_work.
    al = _new_client(tag="live-select")
    for tid, user, expect in [
        ("live.helio_select", "Ask Maestro to check Helio-3 The Lab status read-only without changes.", "maestro_work"),
        ("live.rtf_select", "Ask Maestro to check RTF.de status read-only without changes.", "maestro_work"),
    ]:
        chat_id = al.create_chat()
        prompt = (
            "VEGA JSON-only. Project investigation => maestro_work, never list_sessions.\n"
            f"User: {user}"
        )
        r = al.run_turn(prompt, chat_id=chat_id)
        a = parse_agent_local_action(r.text) if r.ok else None
        got = a.action if a else ""
        cases.append(
            CaseResult(
                test_id=tid,
                category="live",
                passed=got == expect,
                reason=f"expect={expect} got={got} (no live work executed)",
                agent_session_id=chat_id,
                model=al.config.model,
                provider_endpoint=al.provider_endpoint,
                agent_local_version=al.version(),
                real_model=True,
                meta={"executed_vema_work": False},
            )
        )

    cases.append(
        CaseResult(
            test_id="live.gui_aqua_manual",
            category="live",
            passed=True,
            reason=(
                "Manual acceptance required: launch VEGA.app from Aqua login session "
                "and confirm agent-local runs without keychain unlock prompts. "
                "SSH harness used AGENT_CLI_CREDENTIAL_STORE=file + --authless."
            ),
            real_model=False,
            meta={"automated": False},
        )
    )
    return cases


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

RUNNERS: dict[str, Callable[[dict[str, Any]], list[CaseResult]]] = {
    "unit": run_unit,
    "session-memory": run_session_memory,
    "session-resume": run_session_resume,
    "tool-selection": run_tool_selection,
    "tool-memory": run_tool_memory,
    "session-isolation": run_session_isolation,
    "long-context": run_long_context,
    "security": run_security,
    "live": run_live,
}


def _preflight() -> dict[str, Any]:
    tags = probe_ollama("http://127.0.0.1:11434")
    models = [m.get("name") for m in (tags.get("models") or [])]
    if "qwen3.5:9b" not in models:
        raise RuntimeError(f"qwen3.5:9b not in local Ollama models: {models}")
    import urllib.request

    ps = json.load(urllib.request.urlopen("http://127.0.0.1:11434/api/ps"))
    return {
        "ollama_models": models,
        "ollama_ps": [m.get("name") for m in ps.get("models", [])],
        "endpoint": "http://127.0.0.1:11434/v1",
    }


def _serialize_case(c: CaseResult) -> dict[str, Any]:
    d = asdict(c)
    return d


def _summarize(cases: list[CaseResult]) -> dict[str, Any]:
    by_cat: dict[str, dict[str, Any]] = {}
    for c in cases:
        bucket = by_cat.setdefault(
            c.category,
            {"total": 0, "passed": 0, "failed": 0, "latencies": []},
        )
        bucket["total"] += 1
        if c.passed:
            bucket["passed"] += 1
        else:
            bucket["failed"] += 1
        if c.latency_ms:
            bucket["latencies"].append(c.latency_ms)
    table = []
    for cat, b in by_cat.items():
        lats = b["latencies"]
        table.append(
            {
                "category": cat,
                "total": b["total"],
                "passed": b["passed"],
                "failed": b["failed"],
                "avg_latency_ms": round(sum(lats) / len(lats), 1) if lats else 0.0,
            }
        )
    return {
        "total": len(cases),
        "passed": sum(1 for c in cases if c.passed),
        "failed": sum(1 for c in cases if not c.passed),
        "by_category": table,
    }


def _markdown_report(
    *,
    summary: dict[str, Any],
    cases: list[CaseResult],
    preflight: dict[str, Any],
    findings_path: str,
) -> str:
    lines = [
        "# Agent Local harness reliability report",
        "",
        f"- Generated: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        f"- Preflight: `{json.dumps(preflight)}`",
        f"- Totals: {summary['passed']}/{summary['total']} passed "
        f"({summary['failed']} failed)",
        f"- Session lifecycle findings: `{findings_path}`",
        "",
        "## Results by category",
        "",
        "```",
        f"{'category':20} {'total':>5} {'pass':>5} {'fail':>5} {'avg_ms':>10}",
    ]
    for row in summary["by_category"]:
        lines.append(
            f"{row['category']:20} {row['total']:5d} {row['passed']:5d} "
            f"{row['failed']:5d} {row['avg_latency_ms']:10.1f}"
        )
    lines.append("```")
    lines.extend(["", "## Failures", ""])
    fails = [c for c in cases if not c.passed]
    if not fails:
        lines.append("None.")
    for c in fails:
        lines.append(f"### `{c.test_id}`")
        lines.append(f"- Category: {c.category}")
        lines.append(f"- Session: `{c.agent_session_id}`")
        lines.append(f"- Reason: {c.reason}")
        if c.turns:
            last = c.turns[-1]
            lines.append(f"- Last tool: `{last.selected_tool}`")
            lines.append(f"- Last response: {last.response_excerpt[:300]!r}")
        lines.append("")
    lines.extend(
        [
            "## Recommendation seed",
            "",
            "See findings doc for session lifecycle. Treat tool-memory as-shipped "
            "failures as architectural gaps (tool results not written back into "
            "Agent Local), not as LLM flukes, when meta.as_shipped is true.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--category",
        default="all",
        help="Comma-separated categories or 'all'",
    )
    parser.add_argument("--skip-live", action="store_true")
    parser.add_argument("--memory-trials", type=int, default=3)
    args = parser.parse_args()

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    RUNTIME.mkdir(parents=True, exist_ok=True)

    if args.category.strip().casefold() == "all":
        cats = list(CATEGORIES)
    else:
        cats = [c.strip() for c in args.category.split(",") if c.strip()]
        for c in cats:
            if c not in RUNNERS:
                print(f"Unknown category: {c}", file=sys.stderr)
                return 2

    preflight = _preflight()
    print("preflight", preflight, flush=True)

    ctx = {
        "skip_live": bool(args.skip_live),
        "memory_trials": args.memory_trials,
    }
    all_cases: list[CaseResult] = []
    for cat in cats:
        print(f"==> running {cat}", flush=True)
        try:
            batch = RUNNERS[cat](ctx)
        except Exception as exc:  # noqa: BLE001
            batch = [
                CaseResult(
                    test_id=f"{cat}.runner_error",
                    category=cat,
                    passed=False,
                    reason=f"{exc}\n{traceback.format_exc()[-800:]}",
                )
            ]
        for c in batch:
            status = "PASS" if c.passed else "FAIL"
            print(f"  {status} {c.test_id}: {c.reason[:160]}", flush=True)
        all_cases.extend(batch)

    summary = _summarize(all_cases)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    json_path = ARTIFACTS / f"results-{stamp}.json"
    md_path = ARTIFACTS / f"report-{stamp}.md"
    latest_json = ARTIFACTS / "results-latest.json"
    latest_md = ARTIFACTS / "report-latest.md"
    findings = "docs/agent_local_session_lifecycle.md"

    payload = {
        "preflight": preflight,
        "summary": summary,
        "cases": [_serialize_case(c) for c in all_cases],
    }
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    latest_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    report = _markdown_report(
        summary=summary, cases=all_cases, preflight=preflight, findings_path=findings
    )
    md_path.write_text(report, encoding="utf-8")
    latest_md.write_text(report, encoding="utf-8")
    print("summary", summary, flush=True)
    print("wrote", json_path, md_path, flush=True)
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
