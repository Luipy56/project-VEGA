"""Classify VEMA / Maestro client failures for truthful UI copy."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal


TimeoutType = Literal[
    "",
    "http_read",
    "http_connect",
    "sanitize",
    "unknown",
]

ErrorType = Literal[
    "",
    "connection",
    "http_timeout",
    "server_rejection",
    "server_unavailable",
    "uncertain_timeout",
    "client",
    "cancelled",
]


@dataclass(frozen=True)
class ClassifiedError:
    error_type: ErrorType
    timeout_type: TimeoutType
    message: str
    retryable: bool
    uncertain: bool  # Maestro may still have accepted


def classify_exception(exc: BaseException) -> ClassifiedError:
    """Map transport exceptions to operator-safe categories."""
    name = type(exc).__name__
    text = str(exc) or name
    low = text.casefold()

    if name == "TimeoutError" or "timed out" in low or "timeout" in low:
        return ClassifiedError(
            error_type="http_timeout",
            timeout_type="http_read",
            message=text,
            retryable=True,
            uncertain=True,
        )
    if "unreachable" in low or "connection refused" in low or "nodename" in low:
        return ClassifiedError(
            error_type="connection",
            timeout_type="",
            message=text,
            retryable=True,
            uncertain=False,
        )
    if "HTTP 401" in text or "HTTP 403" in text:
        return ClassifiedError(
            error_type="server_rejection",
            timeout_type="",
            message=text,
            retryable=False,
            uncertain=False,
        )
    if "HTTP 5" in text or "status_unavailable" in low:
        return ClassifiedError(
            error_type="server_unavailable",
            timeout_type="",
            message=text,
            retryable=True,
            uncertain=False,
        )
    return ClassifiedError(
        error_type="client",
        timeout_type="",
        message=text,
        retryable=False,
        uncertain=False,
    )


def user_message_for_error(
    classified: ClassifiedError,
    *,
    es: bool = False,
    client_request_id: str = "",
    recovered_state: str = "",
) -> str:
    """Truthful operator-facing text — never claim rejection on bare timeout."""
    cid = (client_request_id or "").strip()
    cid_bit = f" id=`{cid[:12]}…`" if len(cid) > 12 else (f" id=`{cid}`" if cid else "")

    if recovered_state:
        st = recovered_state.strip().casefold()
        if es:
            return (
                f"Maestro ya tenía la petición{cid_bit} en estado `{recovered_state}`. "
                "No reenvío duplicado."
            )[:800]
        return (
            f"Maestro already has the request{cid_bit} in state `{recovered_state}`. "
            "Not sending a duplicate."
        )[:800]

    if classified.error_type == "http_timeout" or classified.uncertain:
        if es:
            return (
                "Tiempo de espera agotado al contactar a Maestro"
                f"{cid_bit}. No confirmo rechazo: la petición puede haberse "
                "aceptado. No reenvío automáticamente."
            )[:800]
        return (
            "Timed out waiting for Maestro"
            f"{cid_bit}. This is not a confirmed rejection — the request may "
            "already be accepted. Not auto-retrying."
        )[:800]

    if classified.error_type == "connection":
        if es:
            return (
                "No pude conectar con Maestro (túnel/gateway)"
                f"{cid_bit}. {classified.message}"
            )[:800]
        return (
            f"Could not reach Maestro (tunnel/gateway){cid_bit}. {classified.message}"
        )[:800]

    if classified.error_type == "server_rejection":
        if es:
            return f"Maestro rechazó la petición{cid_bit}. {classified.message}"[:800]
        return f"Maestro rejected the request{cid_bit}. {classified.message}"[:800]

    if classified.error_type == "server_unavailable":
        if es:
            return (
                f"Maestro no disponible ahora{cid_bit}. {classified.message}"
            )[:800]
        return f"Maestro unavailable now{cid_bit}. {classified.message}"[:800]

    if es:
        return f"Fallo al hablar con Maestro{cid_bit}. {classified.message}"[:800]
    return f"Maestro handoff failed{cid_bit}. {classified.message}"[:800]


def outcome_state_for_error(classified: ClassifiedError) -> str:
    """CommandOutcome.state value."""
    if classified.error_type == "http_timeout" or classified.uncertain:
        return "Timeout"
    if classified.error_type in {"server_rejection"}:
        return "Rejected"
    return "Error"
