"""Cursor Agent Local CLI adapter for Project VEGA (Mac-local Ollama only).

Patterns reuse Maestro's proven agent-local invocation shape
(``--authless``, ``--base-url``, ``--local-agent-api-key``, ``create-chat``,
``--resume``) without importing Maestro or copying remote Ollama endpoints.

Hard rules:
* Inference must target a loopback OpenAI-compat base URL when ``local_only``.
* No cloud model fallback.
* Do not mutate Maestro.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "qwen3.5:9b"
DEFAULT_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_API_KEY = "ollama"
DEFAULT_TIMEOUT_S = 180.0

# Env vars that can accidentally route inference away from local Ollama.
_STRIP_ENV_KEYS = (
    "CURSOR_API_KEY",
    "CURSOR_AUTH_TOKEN",
    "CURSOR_API_ENDPOINT",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "ANTHROPIC_API_KEY",
    "OLLAMA_HOST",  # can point at remote tunnel
)


@dataclass(frozen=True)
class AgentLocalConfig:
    """Runtime config for the Agent Local harness."""

    bin_path: str = ""
    model: str = DEFAULT_MODEL
    base_url: str = DEFAULT_BASE_URL
    api_key: str = DEFAULT_API_KEY
    local_only: bool = True
    session_persistence: bool = False
    timeout_seconds: float = DEFAULT_TIMEOUT_S
    workspace: str = ""
    runtime_root: str = ""
    mode: str = "ask"  # ask = read-only host tools (coding tools blocked)

    @classmethod
    def from_mapping(
        cls,
        raw: Mapping[str, Any] | None,
        *,
        project_root: Path | None = None,
    ) -> AgentLocalConfig:
        data = dict(raw or {})
        root = project_root or Path.cwd()
        runtime = str(data.get("runtime_root") or "").strip()
        if not runtime:
            runtime = str(root / ".runtime" / "agent-local")
        workspace = str(data.get("workspace") or "").strip()
        if not workspace:
            workspace = str(Path(runtime) / "workspace")
        try:
            timeout = float(data.get("timeout_seconds") or DEFAULT_TIMEOUT_S)
        except (TypeError, ValueError):
            timeout = DEFAULT_TIMEOUT_S
        mode = str(data.get("mode") or "ask").strip().casefold() or "ask"
        if mode not in {"ask", "agent"}:
            mode = "ask"
        return cls(
            bin_path=str(data.get("bin") or data.get("bin_path") or "").strip(),
            model=str(data.get("model") or DEFAULT_MODEL).strip() or DEFAULT_MODEL,
            base_url=str(data.get("base_url") or DEFAULT_BASE_URL).strip()
            or DEFAULT_BASE_URL,
            api_key=str(data.get("api_key") or DEFAULT_API_KEY).strip() or DEFAULT_API_KEY,
            local_only=bool(data.get("local_only", True)),
            session_persistence=bool(data.get("session_persistence", False)),
            timeout_seconds=max(5.0, timeout),
            workspace=workspace,
            runtime_root=runtime,
            mode=mode,
        )


@dataclass(frozen=True)
class AgentLocalResult:
    """One Agent Local turn outcome."""

    ok: bool
    text: str
    reason: str
    chat_id: str = ""
    exit_code: int = 0
    elapsed_ms: float = 0.0
    stdout: str = ""
    stderr: str = ""
    model: str = ""
    provider_endpoint: str = ""
    resume_success: bool = False


class AgentLocalError(RuntimeError):
    """Agent Local adapter failure (no cloud fallback)."""


def _is_loopback_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    host = (parsed.hostname or "").strip().casefold()
    return host in {"127.0.0.1", "localhost", "::1"}


def openai_base_url(base_url: str) -> str:
    root = (base_url or "").rstrip("/")
    if not root:
        return "http://127.0.0.1:11434/v1"
    if root.endswith("/v1"):
        return root
    return f"{root}/v1"


def resolve_agent_local_bin(bin_path: str = "") -> str:
    """Resolve ``agent-local`` / ``cursor-agent-local`` without touching cloud ``agent``."""
    env_bin = os.environ.get("VEGA_AGENT_LOCAL_BIN", "").strip()
    candidates: list[Path] = []
    if env_bin:
        candidates.append(Path(env_bin).expanduser())
    if bin_path.strip():
        candidates.append(Path(bin_path).expanduser())
    which = shutil.which("agent-local") or shutil.which("cursor-agent-local")
    if which:
        candidates.append(Path(which))
    home = Path.home()
    candidates.append(home / ".local" / "bin" / "agent-local")
    candidates.append(home / ".local" / "bin" / "cursor-agent-local")
    for p in candidates:
        try:
            if p.is_file() and os.access(p, os.X_OK):
                return str(p.resolve())
        except OSError:
            continue
    raise AgentLocalError(
        "agent-local not found (install cursor-agent-local; "
        "do not use cloud cursor-agent / agent)"
    )


def ensure_runtime_layout(cfg: AgentLocalConfig) -> dict[str, Path]:
    """Create isolated runtime dirs for chats/config/workspace."""
    root = Path(cfg.runtime_root).expanduser()
    chats = root / "chats"
    config_dir = root / "config"
    workspace = Path(cfg.workspace).expanduser()
    for path in (root, chats, config_dir, workspace, workspace / ".cursor"):
        path.mkdir(parents=True, exist_ok=True)
    # Restrictive workspace permissions: deny mutating host tools when possible.
    cli_cfg = workspace / ".cursor" / "cli-config.json"
    if not cli_cfg.is_file():
        cli_cfg.write_text(
            "{\n"
            '  "version": 1,\n'
            '  "permissions": {\n'
            '    "allow": [],\n'
            '    "deny": [\n'
            '      "Shell(*)",\n'
            '      "Write(*)",\n'
            '      "Delete(*)",\n'
            '      "Edit(*)",\n'
            '      "StrReplace(*)",\n'
            '      "WebFetch(*)",\n'
            '      "WebSearch(*)",\n'
            '      "GenerateImage(*)",\n'
            '      "Task(*)",\n'
            '      "MCP(*)"\n'
            "    ]\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )
    # Minimal AGENTS note so the coding prompt is tempered by workspace rules.
    agents = workspace / "AGENTS.md"
    if not agents.is_file():
        agents.write_text(
            "# VEGA Agent Local workspace\n\n"
            "This workspace is a **harness sandbox** for Project VEGA.\n\n"
            "- You are VEGA's conversational Qwen harness, not a coding agent.\n"
            "- Do not edit files, run shell commands, or browse the web.\n"
            "- Answer in JSON per the user prompt contract.\n"
            "- Project investigation uses `maestro_work`, never session catalogs alone.\n",
            encoding="utf-8",
        )
    return {
        "root": root,
        "chats": chats,
        "config": config_dir,
        "workspace": workspace,
    }


def build_subprocess_env(cfg: AgentLocalConfig, paths: Mapping[str, Path]) -> dict[str, str]:
    """Env for agent-local: authless file store + isolated chats; strip remote keys."""
    env = os.environ.copy()
    if cfg.local_only:
        for key in _STRIP_ENV_KEYS:
            env.pop(key, None)
    env["AGENT_CLI_CREDENTIAL_STORE"] = "file"
    env["CURSOR_ENABLE_AUTHLESS"] = "1"
    env["CURSOR_AGENT_CLI_AUTHLESS_MODE"] = "true"
    env["CURSOR_CHATS_DIR"] = str(paths["chats"])
    env["CURSOR_CONFIG_DIR"] = str(paths["config"])
    # Explicit local provider env (CLI flags still win).
    env["CURSOR_LOCAL_AGENT_BASE_URL"] = openai_base_url(cfg.base_url)
    env["CURSOR_LOCAL_AGENT_API_KEY"] = cfg.api_key or DEFAULT_API_KEY
    env["VEGA_AGENT_LOCAL"] = "1"
    return env


def validate_local_only(cfg: AgentLocalConfig) -> str:
    """Return OpenAI-compat endpoint or raise if local_only is violated."""
    endpoint = openai_base_url(cfg.base_url)
    if cfg.local_only and not _is_loopback_url(endpoint):
        raise AgentLocalError(
            f"local_only=true rejects non-loopback provider endpoint: {endpoint}"
        )
    return endpoint


def probe_ollama(base_url: str, *, timeout_s: float = 5.0) -> dict[str, Any]:
    """Lightweight GET /api/tags against the Ollama root (not /v1)."""
    import json
    import urllib.error
    import urllib.request

    root = (base_url or "").rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3].rstrip("/")
    url = f"{root}/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw) if raw else {}
        if not isinstance(data, dict):
            raise AgentLocalError("Ollama /api/tags returned non-object")
        return data
    except urllib.error.URLError as exc:
        raise AgentLocalError(f"local Ollama unreachable at {url}: {exc}") from exc
    except TimeoutError as exc:
        raise AgentLocalError(f"local Ollama timeout at {url}") from exc


class AgentLocalClient:
    """Thin sync wrapper around the ``agent-local`` CLI."""

    def __init__(self, config: AgentLocalConfig) -> None:
        self.config = config
        self.binary = resolve_agent_local_bin(config.bin_path)
        self.paths = ensure_runtime_layout(config)
        self.provider_endpoint = validate_local_only(config)
        self._env = build_subprocess_env(config, self.paths)

    def version(self) -> str:
        proc = subprocess.run(
            [self.binary, "--version"],
            capture_output=True,
            text=True,
            env=self._env,
            timeout=30,
            check=False,
        )
        out = (proc.stdout or "").strip() or (proc.stderr or "").strip()
        if proc.returncode != 0 and not out:
            raise AgentLocalError(f"agent-local --version failed (exit {proc.returncode})")
        return out.splitlines()[-1].strip()

    def create_chat(self) -> str:
        proc = subprocess.run(
            [self.binary, "create-chat"],
            capture_output=True,
            text=True,
            env=self._env,
            timeout=60,
            check=False,
        )
        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()
        if proc.returncode not in (0, None) and not out:
            raise AgentLocalError(f"create-chat failed (exit {proc.returncode}): {err or out}")
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        if not lines:
            raise AgentLocalError(f"create-chat returned empty id (stderr={err[:300]!r})")
        chat_id = lines[-1]
        logger.info("agent-local create-chat id=%s", chat_id)
        return chat_id

    def run_turn(
        self,
        prompt: str,
        *,
        chat_id: str | None = None,
        cancel_event: Any | None = None,
    ) -> AgentLocalResult:
        """Run one noninteractive turn; optional ``--resume``."""
        text = (prompt or "").strip()
        if not text:
            return AgentLocalResult(ok=False, text="", reason="empty prompt")

        # Fail closed if local Ollama is down (no cloud fallback).
        try:
            probe_ollama(self.config.base_url)
        except AgentLocalError as exc:
            return AgentLocalResult(
                ok=False,
                text="",
                reason=str(exc),
                chat_id=chat_id or "",
                model=self.config.model,
                provider_endpoint=self.provider_endpoint,
            )

        resume = (chat_id or "").strip()
        cmd = [
            self.binary,
            "--authless",
            "--base-url",
            self.provider_endpoint,
            "--local-agent-api-key",
            self.config.api_key or DEFAULT_API_KEY,
            "--model",
            self.config.model,
            "--print",
            "--output-format",
            "text",
            "--trust",
            "--workspace",
            str(self.paths["workspace"]),
        ]
        # ask mode blocks mutating coding tools at the harness boundary.
        if self.config.mode == "ask":
            cmd.extend(["--mode", "ask"])
        # Never pass --yolo/--force for VEGA.
        if resume:
            cmd.extend(["--resume", resume])
        cmd.append(text)

        started = time.perf_counter()
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=self._env,
                cwd=str(self.paths["workspace"]),
                start_new_session=True,
            )
        except OSError as exc:
            return AgentLocalResult(
                ok=False,
                text="",
                reason=f"failed to start agent-local: {exc}",
                chat_id=resume,
                model=self.config.model,
                provider_endpoint=self.provider_endpoint,
            )

        try:
            while True:
                if cancel_event is not None and getattr(cancel_event, "is_set", lambda: False)():
                    _kill_process_group(proc)
                    try:
                        proc.communicate(timeout=5)
                    except Exception:
                        pass
                    return AgentLocalResult(
                        ok=False,
                        text="",
                        reason="cancelled",
                        chat_id=resume,
                        exit_code=-1,
                        elapsed_ms=(time.perf_counter() - started) * 1000.0,
                        model=self.config.model,
                        provider_endpoint=self.provider_endpoint,
                    )
                try:
                    stdout, stderr = proc.communicate(timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    if (time.perf_counter() - started) >= self.config.timeout_seconds:
                        _kill_process_group(proc)
                        try:
                            stdout, stderr = proc.communicate(timeout=5)
                        except Exception:
                            stdout, stderr = "", ""
                        return AgentLocalResult(
                            ok=False,
                            text="",
                            reason=(
                                f"agent-local timed out after "
                                f"{self.config.timeout_seconds:.0f}s"
                            ),
                            chat_id=resume,
                            exit_code=-1,
                            elapsed_ms=(time.perf_counter() - started) * 1000.0,
                            stdout=stdout or "",
                            stderr=stderr or "",
                            model=self.config.model,
                            provider_endpoint=self.provider_endpoint,
                            resume_success=bool(resume),
                        )
                    continue
        except Exception as exc:  # noqa: BLE001
            _kill_process_group(proc)
            return AgentLocalResult(
                ok=False,
                text="",
                reason=f"agent-local process error: {exc}",
                chat_id=resume,
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
                model=self.config.model,
                provider_endpoint=self.provider_endpoint,
            )

        elapsed_ms = (time.perf_counter() - started) * 1000.0
        out = (stdout or "").strip()
        err = (stderr or "").strip()
        code = proc.returncode if proc.returncode is not None else -1
        if code != 0 and not out:
            return AgentLocalResult(
                ok=False,
                text="",
                reason=f"agent-local exit {code}: {err or 'no output'}",
                chat_id=resume,
                exit_code=code,
                elapsed_ms=elapsed_ms,
                stdout=out,
                stderr=err,
                model=self.config.model,
                provider_endpoint=self.provider_endpoint,
                resume_success=bool(resume),
            )
        return AgentLocalResult(
            ok=True,
            text=out,
            reason="ok",
            chat_id=resume,
            exit_code=code,
            elapsed_ms=elapsed_ms,
            stdout=out,
            stderr=err,
            model=self.config.model,
            provider_endpoint=self.provider_endpoint,
            resume_success=bool(resume),
        )

    def clear_ephemeral_sessions(self) -> int:
        """Delete isolated chat stores when persistence is off. Returns removed files.

        Agent Local may write under ``CURSOR_CHATS_DIR`` *or* ``CURSOR_CONFIG_DIR/chats``.
        Wipe both when ephemeral.
        """
        if self.config.session_persistence:
            return 0
        roots = [self.paths["chats"], self.paths["config"] / "chats"]
        removed = 0
        for chats in roots:
            if not chats.is_dir():
                continue
            for path in chats.rglob("*"):
                if path.is_file():
                    try:
                        path.unlink()
                        removed += 1
                    except OSError:
                        pass
            for path in sorted(chats.rglob("*"), reverse=True):
                if path.is_dir():
                    try:
                        path.rmdir()
                    except OSError:
                        pass
        return removed


def _kill_process_group(proc: subprocess.Popen[Any]) -> None:
    import signal

    try:
        if proc.pid:
            os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except Exception:
            pass


def agent_local_config_from_app(
    raw: Mapping[str, Any] | None,
    *,
    project_root: Path | None = None,
) -> AgentLocalConfig:
    """Read ``[agent_local]`` (and optional ``[agent]``) from app config mapping."""
    data = dict(raw or {})
    section = data.get("agent_local")
    if not isinstance(section, Mapping):
        section = {}
    return AgentLocalConfig.from_mapping(section, project_root=project_root)


def agent_backend_name(raw: Mapping[str, Any] | None) -> str:
    """Return ``vega_core``, ``agent_local``, ``pydantic_ai``, or legacy ``ollama_structured``."""
    import os

    env = (os.environ.get("VEGA_AGENT_BACKEND") or "").strip().casefold()
    if env in {"vega_core", "vega-core", "core", "minimal_core"}:
        return "vega_core"
    if env in {"agent_local", "agent-local", "local"}:
        return "agent_local"
    if env in {"pydantic_ai", "pydantic-ai", "pydantic"}:
        return "pydantic_ai"
    if env in {"ollama", "ollama_structured", "structured", "legacy"}:
        return "ollama_structured"
    data = dict(raw or {})
    agent = data.get("agent")
    if isinstance(agent, Mapping):
        backend = str(agent.get("backend") or "").strip().casefold()
        if backend in {"vega_core", "vega-core", "core", "minimal_core"}:
            return "vega_core"
        if backend in {"agent_local", "agent-local", "local"}:
            return "agent_local"
        if backend in {"pydantic_ai", "pydantic-ai", "pydantic"}:
            return "pydantic_ai"
        if backend in {"ollama", "ollama_structured", "structured", "legacy"}:
            return "ollama_structured"
    # No explicit backend: pydantic_ai is the product default.
    return "pydantic_ai"
