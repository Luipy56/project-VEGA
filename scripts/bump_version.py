#!/usr/bin/env python3
"""Bump Project VEGA version.

Default: patch +1
  ./scripts/bump_version.py

Operator-only:
  ./scripts/bump_version.py --minor
  ./scripts/bump_version.py --major
  ./scripts/bump_version.py --set 1.2.0
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = ROOT / "version.py"
PATTERN = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.M)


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


def parse_semver(value: str) -> tuple[int, int, int]:
    raw = value[1:] if value.startswith(("v", "V")) else value
    parts = raw.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise SystemExit(f"invalid semver: {value!r} (expected MAJOR.MINOR.PATCH)")
    return int(parts[0]), int(parts[1]), int(parts[2])


def main() -> int:
    parser = argparse.ArgumentParser(description="Bump Project VEGA version")
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--patch", action="store_true", help="Bump patch (default)")
    g.add_argument("--minor", action="store_true", help="Bump minor; reset patch to 0 (operator)")
    g.add_argument("--major", action="store_true", help="Bump major; reset minor/patch to 0 (operator)")
    g.add_argument("--set", metavar="X.Y.Z", help="Set exact version (operator)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    current = read_version()
    major, minor, patch = parse_semver(current)

    if args.set:
        new = "{}.{}.{}".format(*parse_semver(args.set))
    elif args.major:
        new = f"{major + 1}.0.0"
    elif args.minor:
        new = f"{major}.{minor + 1}.0"
    else:
        # default and --patch
        new = f"{major}.{minor}.{patch + 1}"

    print(f"{current} -> {new}")
    if args.dry_run:
        return 0
    write_version(new)
    return 0


if __name__ == "__main__":
    sys.exit(main())
