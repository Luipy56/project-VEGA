#!/usr/bin/env python3
"""Bump Project VEGA version.

Default: patch +1
  ./scripts/bump_version.py

Operator-only:
  ./scripts/bump_version.py --minor
  ./scripts/bump_version.py --major
  ./scripts/bump_version.py --set 1.2.0
  ./scripts/bump_version.py --set 0.0.128-fork

A trailing suffix such as ``-fork`` is preserved on patch/minor/major bumps.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = ROOT / "version.py"
PATTERN = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.M)
VERSION_RE = re.compile(
    r"^(?:[vV])?(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)"
    r"(?:-(?P<suffix>[A-Za-z0-9._]+))?$"
)


def read_version() -> str:
    text = VERSION_FILE.read_text(encoding="utf-8")
    m = PATTERN.search(text)
    if not m:
        raise SystemExit(f"__version__ not found in {VERSION_FILE}")
    return m.group(1)


def write_version(new: str) -> None:
    text = VERSION_FILE.read_text(encoding="utf-8")
    if not PATTERN.search(text):
        raise SystemExit(f"__version__ not found in {VERSION_FILE}")
    updated = PATTERN.sub(f'__version__ = "{new}"', text, count=1)
    VERSION_FILE.write_text(updated, encoding="utf-8")


def parse_semver(value: str) -> tuple[int, int, int, str]:
    m = VERSION_RE.match(value.strip())
    if not m:
        raise SystemExit(
            f"invalid semver: {value!r} (expected MAJOR.MINOR.PATCH or MAJOR.MINOR.PATCH-suffix)"
        )
    return (
        int(m.group("major")),
        int(m.group("minor")),
        int(m.group("patch")),
        m.group("suffix") or "",
    )


def format_semver(major: int, minor: int, patch: int, suffix: str) -> str:
    base = f"{major}.{minor}.{patch}"
    return f"{base}-{suffix}" if suffix else base


def main() -> int:
    parser = argparse.ArgumentParser(description="Bump Project VEGA version")
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--patch", action="store_true", help="Bump patch (default)")
    g.add_argument("--minor", action="store_true", help="Bump minor; reset patch to 0 (operator)")
    g.add_argument("--major", action="store_true", help="Bump major; reset minor/patch to 0 (operator)")
    g.add_argument("--set", metavar="X.Y.Z[-suffix]", help="Set exact version (operator)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    current = read_version()
    major, minor, patch, suffix = parse_semver(current)

    if args.set:
        new = format_semver(*parse_semver(args.set))
    elif args.major:
        new = format_semver(major + 1, 0, 0, suffix)
    elif args.minor:
        new = format_semver(major, minor + 1, 0, suffix)
    else:
        # default and --patch
        new = format_semver(major, minor, patch + 1, suffix)

    print(f"{current} -> {new}")
    if args.dry_run:
        return 0
    write_version(new)
    return 0


if __name__ == "__main__":
    sys.exit(main())
