"""Project VEGA semantic version.

Policy:
* Patch increments on every material update (default bump).
* Minor and major change only when the operator explicitly asks.
"""

from __future__ import annotations

__version__ = "0.0.125"


def version_tuple() -> tuple[int, int, int]:
    parts = __version__.split(".")
    if len(parts) != 3:
        raise ValueError(f"invalid version: {__version__!r}")
    return int(parts[0]), int(parts[1]), int(parts[2])


def format_version(prefix: str = "v") -> str:
    return f"{prefix}{__version__}"
