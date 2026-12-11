"""Phase 2 temporal context: buffer, retrieval, Ollama client, wake router, VEMA stub."""

from __future__ import annotations

from context.buffer import ContextConfig, TemporalBuffer, TemporalFragment
from context.config_io import (
    clamp_retention_minutes,
    minutes_to_seconds,
    seconds_to_minutes,
    update_context_toml,
    update_vema_toml,
)
from context.maestro_client import (
    MaestroClient,
    MaestroClientError,
    StubMaestroClient,
    VemaConfig,
    maestro_client_from_mapping,
)
from context.ollama_client import (
    OllamaChatResult,
    OllamaClient,
    OllamaConfig,
    OllamaHealth,
    health_check,
)
from context.retrieve import (
    format_for_prompt,
    retrieve_last_segments,
    retrieve_near,
    retrieve_recent_cluster,
)
from context.router import (
    CONTEXT_INTENT,
    SYSTEM_PROMPT,
    VEMA_INTENT,
    ContextRouteResult,
    VemaRouteResult,
    answer_context_query,
    answer_vema_query,
    is_context_query,
    is_vema_query,
    normalize_query,
)
from context.vema_sanitize import (
    VemaSanitizeResult,
    ollama_client_for_vema,
    resolve_vema_ollama_model,
    sanitize_for_maestro,
)

__all__ = [
    "CONTEXT_INTENT",
    "ContextConfig",
    "ContextRouteResult",
    "MaestroClient",
    "MaestroClientError",
    "OllamaChatResult",
    "OllamaClient",
    "OllamaConfig",
    "OllamaHealth",
    "StubMaestroClient",
    "SYSTEM_PROMPT",
    "TemporalBuffer",
    "TemporalFragment",
    "VEMA_INTENT",
    "VemaConfig",
    "VemaRouteResult",
    "VemaSanitizeResult",
    "answer_context_query",
    "answer_vema_query",
    "clamp_retention_minutes",
    "format_for_prompt",
    "health_check",
    "is_context_query",
    "is_vema_query",
    "maestro_client_from_mapping",
    "minutes_to_seconds",
    "normalize_query",
    "ollama_client_for_vema",
    "resolve_vema_ollama_model",
    "retrieve_last_segments",
    "retrieve_near",
    "retrieve_recent_cluster",
    "sanitize_for_maestro",
    "seconds_to_minutes",
    "update_context_toml",
    "update_vema_toml",
]
