"""Project VEGA semantic version.

Policy:
* Patch increments on every material update (default bump).
* Minor and major change only when the operator explicitly asks.
* Experimental worktree builds keep a ``-fork`` suffix so the GUI
  title is distinct from installed release apps (e.g. 0.0.118).
"""

from __future__ import annotations

import re

__version__ = "0.0.135-fork"

_VERSION_RE = re.compile(
    r"^(?:[vV])?(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)"
    r"(?:-(?P<suffix>[A-Za-z0-9._]+))?$"
)


def parse_version(value: str | None = None) -> tuple[int, int, int, str]:
    raw = __version__ if value is None else value
    m = _VERSION_RE.match(str(raw).strip())
    if not m:
        raise ValueError(f"invalid version: {raw!r}")
    return (
        int(m.group("major")),
        int(m.group("minor")),
        int(m.group("patch")),
        m.group("suffix") or "",
    )


def version_tuple() -> tuple[int, int, int]:
    major, minor, patch, _suffix = parse_version()
    return major, minor, patch


def format_version(prefix: str = "v") -> str:
    return f"{prefix}{__version__}"
