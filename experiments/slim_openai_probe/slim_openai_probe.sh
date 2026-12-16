#!/bin/bash
# Isolated pydantic-ai-slim[openai] probe — does not modify project venv/deps.
set -euo pipefail
ROOT="/Users/luipy/Repos/project-VEGA-v1-phase1-memory"
PROBE="$ROOT/experiments/slim_openai_probe"
rm -rf "$PROBE"
mkdir -p "$PROBE"
# Prefer python3.12 to match project; fall back.
PY=python3.12
command -v "$PY" >/dev/null || PY=python3
"$PY" -m venv "$PROBE/venv"
# shellcheck disable=SC1091
source "$PROBE/venv/bin/activate"
pip install -q --upgrade pip
pip install -q 'pydantic-ai-slim[openai]==2.81.0'
python - <<'PY'
import json
from importlib.metadata import version, packages_distributions
from pathlib import Path

report = {"ok": True, "packages": {}, "imports": {}, "missing_for_sliding_window": []}
for name in ("pydantic-ai-slim", "openai", "tiktoken", "httpx", "httpx2", "pydantic"):
    try:
        report["packages"][name] = version(name)
    except Exception as exc:
        report["packages"][name] = f"missing:{type(exc).__name__}"

checks = {
    "Agent": "from pydantic_ai import Agent",
    "Conversation": "from pydantic_ai import Conversation",
    "NativeOutput": "from pydantic_ai import NativeOutput",
    "CompactionThreshold": "from pydantic_ai.capabilities import CompactionThreshold",
    "NativeCompaction": "from pydantic_ai.capabilities import NativeCompaction",
    "OpenAIChatModel": "from pydantic_ai.models.openai import OpenAIChatModel",
    "OpenAIProvider": "from pydantic_ai.providers.openai import OpenAIProvider",
    "TestModel": "from pydantic_ai.models.test import TestModel",
}
for label, stmt in checks.items():
    try:
        exec(stmt)
        report["imports"][label] = "ok"
    except Exception as exc:
        report["imports"][label] = f"FAIL:{type(exc).__name__}:{exc}"
        report["ok"] = False

try:
    from pydantic_ai.capabilities import SlidingWindowCompaction  # noqa: F401
    report["imports"]["SlidingWindowCompaction_in_capabilities"] = "unexpectedly present"
except Exception as exc:
    report["imports"]["SlidingWindowCompaction_in_capabilities"] = f"absent:{type(exc).__name__}"
    report["missing_for_sliding_window"].append("pydantic_ai.capabilities.SlidingWindowCompaction")

try:
    import pydantic_ai_harness  # noqa: F401
    report["imports"]["pydantic_ai_harness"] = "present"
except Exception as exc:
    report["imports"]["pydantic_ai_harness"] = f"absent:{type(exc).__name__}"
    report["missing_for_sliding_window"].append("pydantic-ai-harness package")

out = Path("/Users/luipy/Repos/project-VEGA-v1-phase1-memory/experiments/slim_openai_probe/slim_probe_result.json")
out.write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
PY
