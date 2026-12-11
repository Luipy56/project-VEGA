"""Phase 2 temporal context: buffer, retrieval, Ollama client, wake router."""

from __future__ import annotations

from context.buffer import ContextConfig, TemporalBuffer, TemporalFragment
from context.config_io import (
    clamp_retention_minutes,
    minutes_to_seconds,
    seconds_to_minutes,
    update_context_toml,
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
    ContextRouteResult,
    answer_context_query,
    is_context_query,
    normalize_query,
)

__all__ = [
    "CONTEXT_INTENT",
    "ContextConfig",
    "ContextRouteResult",
    "OllamaChatResult",
    "OllamaClient",
    "OllamaConfig",
    "OllamaHealth",
    "SYSTEM_PROMPT",
    "TemporalBuffer",
    "TemporalFragment",
    "answer_context_query",
    "clamp_retention_minutes",
    "format_for_prompt",
    "health_check",
    "is_context_query",
    "minutes_to_seconds",
    "normalize_query",
    "retrieve_last_segments",
    "retrieve_near",
    "retrieve_recent_cluster",
    "seconds_to_minutes",
    "update_context_toml",
]
