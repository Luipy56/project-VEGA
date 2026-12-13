#!/usr/bin/env python3
"""Export VEGA logs for a time window (offline, sanitized)."""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from listen.logging_util import (  # noqa: E402
    file_for_component,
    log_dir,
    sanitize_fields,
)
from version import __version__  # noqa: E402

COMPONENTS = ("app", "ui", "voice", "routing", "agent", "vema")
_SECRET_RE = re.compile(
    r"(api[_-]?key|authorization|bearer\s+[a-z0-9._\-]+|password\s*[:=]\s*\S+)",
    re.IGNORECASE,
)


def _parse_ts(raw: str) -> datetime | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def _window(args: argparse.Namespace) -> tuple[datetime, datetime]:
    now = datetime.now().astimezone()
    if args.last:
        text = args.last.strip().casefold()
        mult = 60
        if text.endswith("h"):
            mult = 3600
            text = text[:-1]
        elif text.endswith("m"):
            mult = 60
            text = text[:-1]
        elif text.endswith("s"):
            mult = 1
            text = text[:-1]
        start = now - timedelta(seconds=float(text) * mult)
        return start, now
    if args.date:
        day = datetime.strptime(args.date, "%Y-%m-%d").date()
        tz = now.tzinfo
        start = datetime(day.year, day.month, day.day, tzinfo=tz)
        end = start + timedelta(days=1)
        return start, end
    return now - timedelta(minutes=30), now


def _wanted_files(components: list[str]) -> set[str]:
    names = set()
    for c in components:
        c = c.strip().casefold()
        if c in COMPONENTS:
            names.add(f"{c}.jsonl")
        else:
            names.add(file_for_component(c))
    return names


def _iter_candidates(root: Path, wanted: set[str]) -> list[Path]:
    out: list[Path] = []
    if not root.exists():
        return out
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if p.name.endswith(".lock"):
            continue
        base = p.name
        # agent.jsonl or agent.jsonl.1
        stem = base
        if re.search(r"\.\d+$", base):
            stem = base.rsplit(".", 1)[0]
        if stem in wanted or base in wanted:
            out.append(p)
        if base in {"launcher.log", "listener.log"} and "app.jsonl" in wanted:
            out.append(p)
    return sorted(out)


def _sanitize_line(line: str) -> str | None:
    raw = line.strip()
    if not raw:
        return None
    if _SECRET_RE.search(raw) and not raw.startswith("{"):
        return None
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError:
        return raw[:500]
    if not isinstance(obj, dict):
        return None
    cleaned = sanitize_fields(obj)
    return json.dumps(cleaned, ensure_ascii=False)


def collect(root: Path, start: datetime, end: datetime, components: list[str]) -> dict:
    wanted = _wanted_files(components)
    files = _iter_candidates(root, wanted)
    buckets: dict[str, list[str]] = {}
    counts = 0
    for path in files:
        rel = str(path.relative_to(root)) if path.is_relative_to(root) else path.name
        kept: list[str] = []
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            ts = None
            try:
                obj = json.loads(line)
                ts = _parse_ts(str(obj.get("ts") or ""))
            except json.JSONDecodeError:
                ts = None
            if ts is not None:
                ts_local = ts if ts.tzinfo else ts.replace(tzinfo=start.tzinfo)
                if ts_local < start or ts_local >= end:
                    continue
            elif path.suffix == ".log":
                # text logs: include whole file if mtime in window
                mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=start.tzinfo)
                if mtime < start or mtime >= end + timedelta(days=1):
                    continue
            sanitized = _sanitize_line(line)
            if sanitized:
                kept.append(sanitized)
        if kept:
            buckets[rel] = kept
            counts += len(kept)
    return {"files": buckets, "events": counts, "sources": [str(p) for p in files]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export VEGA diagnostic logs")
    parser.add_argument("--last", default="", help="Window like 30m or 2h")
    parser.add_argument("--date", default="", help="Local calendar day YYYY-MM-DD")
    parser.add_argument(
        "--components",
        default="app,ui,voice,routing,agent,vema",
        help="Comma-separated component files",
    )
    parser.add_argument("--output", default="", help="Output zip path")
    parser.add_argument(
        "--log-dir",
        default="",
        help="Override log root (default VEGA_LOG_DIR / logs/)",
    )
    args = parser.parse_args(argv)
    start, end = _window(args)
    root = Path(args.log_dir) if args.log_dir else log_dir()
    comps = [c.strip() for c in args.components.split(",") if c.strip()]
    result = collect(root, start, end, comps)
    out = Path(args.output) if args.output else Path(
        f"vega-diagnostics-{start.strftime('%Y%m%dT%H%M')}.zip"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "version": __version__,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "components": comps,
        "events": result["events"],
        "files": sorted(result["files"]),
        "log_dir": str(root),
    }
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")
        for rel, lines in result["files"].items():
            zf.writestr(rel.replace("\\", "/"), "\n".join(lines) + "\n")
    print(str(out), "events", result["events"], "files", len(result["files"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
