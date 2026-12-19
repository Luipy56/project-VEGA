"""Generative Ollama model selection for VEGA (client-side preference).

Ollama has no server-wide default model — each request must send ``model``.
Official inventory: ``GET /api/tags`` (https://docs.ollama.com/api/tags).

VEGA persists the operator's last choice in ``config.local.toml`` and falls
back to ``qwen3.5:9b`` when unset or empty. Nothing else is hard-coded as the
active selection.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Mapping

# Sole hard-coded fallback when no preference is stored / resolved.
FALLBACK_MODEL = "qwen3.5:9b"
DEFAULT_OLLAMA_BASE = "http://127.0.0.1:11434"


def resolve_generative_model(raw: Mapping[str, Any] | None) -> str:
    """Effective chat model: pydantic_ai → context → agent_local → fallback."""
    data = dict(raw or {})
    for section in ("pydantic_ai", "context", "agent_local"):
        block = data.get(section)
        if not isinstance(block, Mapping):
            continue
        key = "model" if section != "context" else "ollama_model"
        value = str(block.get(key) or "").strip()
        if value:
            return value
    return FALLBACK_MODEL


def ollama_base_url(raw: Mapping[str, Any] | None) -> str:
    data = dict(raw or {})
    ctx = data.get("context") if isinstance(data.get("context"), Mapping) else {}
    pai = data.get("pydantic_ai") if isinstance(data.get("pydantic_ai"), Mapping) else {}
    base = str(ctx.get("ollama_base_url") or "").strip()
    if not base:
        # pydantic_ai uses OpenAI shim …/v1 — strip for native tags API
        base = str(pai.get("base_url") or "").strip()
        if base.endswith("/v1"):
            base = base[: -len("/v1")]
    return (base or DEFAULT_OLLAMA_BASE).rstrip("/")


def list_ollama_model_names(
    *,
    base_url: str = DEFAULT_OLLAMA_BASE,
    timeout_s: float = 5.0,
) -> tuple[bool, list[str], str]:
    """Return (ok, names, detail) from GET /api/tags."""
    url = f"{base_url.rstrip('/')}/api/tags"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        return False, [], f"ollama_unreachable: {exc}"
    except Exception as exc:  # noqa: BLE001
        return False, [], f"{type(exc).__name__}: {exc}"
    names: list[str] = []
    for item in payload.get("models") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("model") or "").strip()
        if name and name not in names:
            names.append(name)
    names.sort(key=str.casefold)
    return True, names, "ok"


def apply_generative_model_to_raw(raw: dict[str, Any], model: str) -> str:
    """Update in-memory merged config sections. Returns cleaned model name."""
    cleaned = (model or "").strip() or FALLBACK_MODEL
    pai = raw.setdefault("pydantic_ai", {})
    if isinstance(pai, dict):
        pai["model"] = cleaned
    ctx = raw.setdefault("context", {})
    if isinstance(ctx, dict):
        ctx["ollama_model"] = cleaned
    al = raw.setdefault("agent_local", {})
    if isinstance(al, dict):
        al["model"] = cleaned
    return cleaned


def local_config_path(config_toml: Path) -> Path:
    return config_toml.with_name("config.local.toml")


def list_loaded_ollama_models(
    *,
    base_url: str = DEFAULT_OLLAMA_BASE,
    timeout_s: float = 5.0,
) -> tuple[bool, list[str], str]:
    """Return (ok, names, detail) from GET /api/ps. Residency, not inventory."""
    url = f"{base_url.rstrip('/')}/api/ps"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        return False, [], f"ollama_unreachable: {exc}"
    except Exception as exc:  # noqa: BLE001
        return False, [], f"{type(exc).__name__}: {exc}"
    names: list[str] = []
    for item in payload.get("models") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("model") or "").strip()
        if name and name not in names:
            names.append(name)
    return True, names, "ok"


def model_is_loaded(model: str, loaded: list[str]) -> bool:
    want = (model or "").strip()
    if not want:
        return False
    if want in loaded:
        return True
    stem = want.split(":")[0]
    return any(stem and stem == str(name).split(":")[0] and want.split(":")[-1] in str(name) for name in loaded) or any(
        str(name).startswith(want) or want.startswith(str(name)) for name in loaded
    )


def load_ollama_model(
    model: str,
    *,
    base_url: str = DEFAULT_OLLAMA_BASE,
    timeout_s: float = 120.0,
) -> tuple[bool, str]:
    """Ask Ollama to load an installed model. Never pulls or downloads."""
    cleaned = (model or "").strip()
    if not cleaned:
        return False, "empty_model"
    body = json.dumps(
        {
            "model": cleaned,
            "prompt": "OK",
            "stream": False,
            "keep_alive": "30m",
            "options": {"num_predict": 1},
            "think": False,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"
    if payload.get("error"):
        return False, str(payload.get("error"))
    ok, loaded, detail = list_loaded_ollama_models(base_url=base_url)
    if not ok:
        return False, detail
    if not model_is_loaded(cleaned, loaded):
        return False, "model_not_resident_after_load"
    return True, "ok"
