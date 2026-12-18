#!/usr/bin/env python3
"""Export one VEGA Core experimental run as a local ZIP. Stdlib only.

Does not mix previous runs. Filters JSONL lines by run_id when present.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

JSONL_NAMES = (
    "conversation.jsonl",
    "app.jsonl",
    "agent.jsonl",
    "voice.jsonl",
    "ui.jsonl",
    "routing.jsonl",
)
TEXT_NAMES = ("conversation.txt", "listener.log", "launcher.log")


def _default_log_root() -> Path:
    env = (os.environ.get("VEGA_LOG_DIR") or "").strip()
    if env:
        return Path(env)
    return ROOT / "logs" / "vega-core-experimental"


def find_latest_run(base: Path) -> tuple[str, Path]:
    runs = base / "runs"
    if runs.is_dir():
        dirs = [p for p in runs.iterdir() if p.is_dir()]
        if dirs:
            latest = max(dirs, key=lambda p: p.stat().st_mtime)
            return latest.name, latest
    # Fallback: current VEGA_LOG_DIR is already the run folder.
    rid = (os.environ.get("VEGA_RUN_ID") or "").strip()
    if rid and base.name == rid:
        return rid, base
    # Last resort: newest run_id seen in jsonl under base.
    newest_id = ""
    newest_mtime = -1.0
    for path in base.rglob("*.jsonl"):
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        if mtime < newest_mtime:
            continue
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                row = json.loads(line)
                rid = str(row.get("run_id") or "")
                if rid:
                    newest_id = rid
                    newest_mtime = mtime
        except Exception:
            continue
    if newest_id:
        return newest_id, base
    raise SystemExit(f"no run found under {base}")


def _iter_day_dirs(run_dir: Path) -> list[Path]:
    days = []
    for child in sorted(run_dir.iterdir() if run_dir.is_dir() else []):
        if child.is_dir() and len(child.name) == 10 and child.name[4] == "-":
            days.append(child)
    if not days and run_dir.is_dir():
        days.append(run_dir)
    return days


def _filter_jsonl(paths: list[Path], run_id: str) -> str:
    lines: list[str] = []
    for path in paths:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            rid = str(row.get("run_id") or "")
            if rid and rid != run_id:
                continue
            if not rid and run_id and path.name != "conversation.jsonl":
                # Keep untagged lines only when the file lives inside this run dir.
                pass
            lines.append(json.dumps(row, ensure_ascii=False))
    return ("\n".join(lines) + ("\n" if lines else ""))


def _concat_text(paths: list[Path]) -> str:
    chunks: list[str] = []
    for path in paths:
        if path.is_file():
            chunks.append(path.read_text(encoding="utf-8"))
    return "".join(chunks)


def _load_turns(diag: Path) -> list[dict[str, Any]]:
    turns: list[dict[str, Any]] = []
    if not diag.is_dir():
        return turns
    for path in sorted(diag.glob("turn-*.json")):
        try:
            turns.append(json.loads(path.read_text(encoding="utf-8")))
        except Exception:
            continue
    turns.sort(key=lambda r: int(r.get("turn_index") or 0))
    return turns


def build_performance_summary(turns: list[dict[str, Any]]) -> dict[str, Any]:
    rows = []
    for turn in turns:
        perf = turn.get("performance") if isinstance(turn.get("performance"), dict) else {}
        rows.append(
            {
                "turn_id": turn.get("turn_id"),
                "turn_index": turn.get("turn_index"),
                "request_id": turn.get("request_id"),
                "performance": perf,
            }
        )
    return {"turn_count": len(rows), "turns": rows}


def export_run(
    *,
    run_id: str,
    run_dir: Path,
    dest_zip: Path,
) -> Path:
    day_dirs = _iter_day_dirs(run_dir)
    staging_files: dict[str, bytes] = {}

    for name in JSONL_NAMES:
        paths = [d / name for d in day_dirs]
        # Also accept files placed at the run root.
        paths.append(run_dir / name)
        text = _filter_jsonl(paths, run_id)
        if text:
            staging_files[name] = text.encode("utf-8")

    for name in TEXT_NAMES:
        paths = [d / name for d in day_dirs]
        paths.append(run_dir / name)
        text = _concat_text(paths)
        if text:
            staging_files[name] = text.encode("utf-8")

    diag = run_dir / "core_diag"
    if not diag.is_dir():
        # Older layout kept core_diag beside daily folders.
        alt = run_dir / "core_diag"
        diag = alt
    turns = _load_turns(diag)
    # If this export is filtering a mixed legacy folder, keep turns for run_id.
    kept_turns = []
    for turn in turns:
        rid = str(turn.get("run_id") or "")
        if rid and rid != run_id:
            continue
        kept_turns.append(turn)
    if diag.is_dir():
        for path in sorted(diag.rglob("*")):
            if not path.is_file():
                continue
            if path.name.startswith("turn-") and path.suffix == ".json":
                try:
                    row = json.loads(path.read_text(encoding="utf-8"))
                except Exception:
                    continue
                rid = str(row.get("run_id") or "")
                if rid and rid != run_id:
                    continue
            rel = Path("core_diag") / path.relative_to(diag)
            staging_files[str(rel)] = path.read_bytes()

    for snap in (
        "system_prompt.txt",
        "schema.json",
        "schema_response_only.json",
        "run_manifest.json",
    ):
        src = diag / snap
        if src.is_file():
            staging_files[f"core_diag/{snap}"] = src.read_bytes()
            if snap != "run_manifest.json":
                staging_files[snap] = src.read_bytes()

    manifest_path = run_dir / "run_manifest.json"
    if manifest_path.is_file():
        staging_files["run_manifest.json"] = manifest_path.read_bytes()
    elif "run_manifest.json" not in staging_files:
        manifest = {
            "run_id": run_id,
            "exported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "source_dir": str(run_dir),
            "turn_count": len(kept_turns),
        }
        staging_files["run_manifest.json"] = (
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8")

    summary = build_performance_summary(kept_turns)
    staging_files["performance_summary.json"] = (
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n"
    ).encode("utf-8")

    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in sorted(staging_files.items()):
            zf.writestr(name, data)
    return dest_zip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export one VEGA Core run ZIP")
    parser.add_argument("--log-root", default="", help="Experimental log root")
    parser.add_argument("--run-id", default="", help="Run id (default: latest)")
    parser.add_argument("--out", default="", help="Destination ZIP path")
    args = parser.parse_args(argv)

    base = Path(args.log_root) if args.log_root else _default_log_root()
    if args.run_id:
        run_id = args.run_id
        candidate = base / "runs" / run_id
        run_dir = candidate if candidate.is_dir() else base
    else:
        run_id, run_dir = find_latest_run(base)

    out = (
        Path(args.out)
        if args.out
        else (base / "exports" / f"{run_id}.zip")
    )
    path = export_run(run_id=run_id, run_dir=run_dir, dest_zip=out)
    print(str(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
