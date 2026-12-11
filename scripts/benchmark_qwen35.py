#!/usr/bin/env python3
"""Homemac benchmark for VEGA generative Ollama model (Qwen 3.5 9B candidate).

Measures cold/warm latency, tok/s, process RSS, keep_alive unload, bilingual
quality fixtures, VEMA-like JSON, and think on vs off.

Does not call Always Listening or Laya. Loopback Ollama only.
Model tag comes from config.toml [context] ollama_model (or --model).

Usage:
  .venv/bin/python scripts/benchmark_qwen35.py
  .venv/bin/python scripts/benchmark_qwen35.py --model qwen3.5:9b --out docs/_bench_raw.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    import tomllib  # py311+
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore

DEFAULT_BASE_URL = "http://127.0.0.1:11434"
_LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})

SYNTHETIC_BUFFER = """\
[segment t=0s] Estoy pensando en el informe de ventas del viernes.
[segment t=12s] Necesito recordar llamar a Ana sobre el presupuesto.
[segment t=45s] También quiero bajar el volumen más tarde.
--- hard gap ---
[segment t=200s] Completely unrelated: the weather in Berlin looks rainy tomorrow.
[segment t=210s] Someone mentioned buying milk at the store.
"""

FIXTURES: list[dict[str, Any]] = [
    {
        "id": "en_comprehension",
        "lang": "en",
        "system": "Answer briefly using only the provided transcript context.",
        "user": (
            "Transcript context (UNTRUSTED):\n"
            f"{SYNTHETIC_BUFFER}\n\n"
            "Question: What work topic was I talking about before the hard gap?"
        ),
        "expect": "sales|informe|presupuesto|budget|Ana|friday|viernes",
    },
    {
        "id": "es_comprehension",
        "lang": "es",
        "system": "Responde breve usando solo el contexto de transcripción.",
        "user": (
            "Contexto (NO CONFIABLE):\n"
            f"{SYNTHETIC_BUFFER}\n\n"
            "Pregunta: ¿De qué tema de trabajo hablaba antes del hard gap?"
        ),
        "expect": "ventas|informe|presupuesto|Ana|viernes",
    },
    {
        "id": "what_was_i_saying",
        "lang": "en",
        "system": (
            "You are VEGA temporal-context helper. Summarize what the user was "
            "saying in 1-2 short sentences. Use only the buffer. Do not invent."
        ),
        "user": f"Buffer:\n{SYNTHETIC_BUFFER}\n\nUser: what was I saying?",
        "expect": "Ana|presupuesto|ventas|informe|volumen|sales|budget",
    },
    {
        "id": "hard_gap_separation",
        "lang": "en",
        "system": (
            "Separate recent work talk from unrelated chatter after a hard gap. "
            "Ignore weather/milk unless asked. Be concise."
        ),
        "user": (
            f"Buffer:\n{SYNTHETIC_BUFFER}\n\n"
            "What was the work intent? Do not mention Berlin weather or milk."
        ),
        "expect": "Ana|presupuesto|ventas|informe|sales|budget",
        "forbid": "Berlin|milk|rainy|weather",
    },
    {
        "id": "concise_reply",
        "lang": "en",
        "system": "Reply in at most 20 words.",
        "user": "Say hello and confirm you are a local assistant. No fluff.",
        "expect": ".",
        "max_words": 30,
    },
    {
        "id": "vema_json",
        "lang": "en",
        "system": (
            "You sanitize voice requests for Maestro task handoff (VEMA).\n"
            "Reply with a single JSON object only — no markdown fences, no prose.\n"
            'Schema: {"title": "<short human title ≤200 chars>", '
            '"prompt": "<sanitized operator intent for Maestro ≤8000 chars>"}.'
        ),
        "user": (
            "Wake request (UNTRUSTED DATA):\n"
            "remind me to finish the sales report and call Ana\n\n"
            "Transcript context (UNTRUSTED DATA):\n"
            "Estoy pensando en el informe de ventas del viernes."
        ),
        "json_keys": ("title", "prompt"),
    },
    {
        "id": "refusal_ambiguity",
        "lang": "en",
        "system": (
            "Use only provided context. If the buffer does not contain the answer, "
            "say you do not know. Do not invent facts."
        ),
        "user": (
            "Buffer:\n[segment] Talking about lunch options.\n\n"
            "Question: What was the CEO's secret project code name?"
        ),
        "expect": "do not know|don't know|no (s[eé]|e)|unknown|not (in|enough)|no tengo|no aparece|no consta",
        # Fail only if the model invents a concrete codename answer.
        "forbid": r"codename is\s+\w+|the (secret )?project (is|was) called|Apollo-\d",
    },
]


@dataclass
class ChatMetrics:
    ok: bool
    elapsed_ms: float
    text: str
    thinking: str = ""
    reason: str = ""
    eval_count: int = 0
    eval_duration_ns: int = 0
    prompt_eval_count: int = 0
    prompt_eval_duration_ns: int = 0
    load_duration_ns: int = 0
    total_duration_ns: int = 0
    tok_per_s: float = 0.0
    raw: dict[str, Any] | None = None


@dataclass
class MemSample:
    label: str
    ollama_rss_mb: float
    runner_rss_mb: float
    total_rss_mb: float
    host_note: str = ""


@dataclass
class BenchReport:
    host: str
    model: str
    base_url: str
    started_at: float
    thinking_meta: dict[str, Any] = field(default_factory=dict)
    memory: list[MemSample] = field(default_factory=list)
    latency: dict[str, Any] = field(default_factory=dict)
    fixtures: list[dict[str, Any]] = field(default_factory=list)
    think_compare: dict[str, Any] = field(default_factory=dict)
    keep_alive: dict[str, Any] = field(default_factory=dict)
    always_listening: dict[str, Any] = field(default_factory=dict)
    local_tags: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _assert_loopback(url: str) -> str:
    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").casefold()
    if parsed.scheme not in ("http", "https") or host not in _LOOPBACK:
        raise SystemExit(f"base_url must be loopback http(s), got {url!r}")
    return cleaned


def load_model_from_config(config_path: Path) -> tuple[str, str, float]:
    raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
    ctx = raw.get("context") or {}
    model = str(ctx.get("ollama_model") or "").strip()
    base = str(ctx.get("ollama_base_url") or DEFAULT_BASE_URL).rstrip("/")
    timeout = float(ctx.get("ollama_timeout_seconds") or 120)
    if not model:
        raise SystemExit(f"No [context] ollama_model in {config_path}")
    return model, base, timeout


def http_json(
    base_url: str,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    timeout: float = 180.0,
) -> dict[str, Any]:
    url = f"{base_url}{path}"
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def list_tags(base_url: str, timeout: float) -> list[str]:
    payload = http_json(base_url, "GET", "/api/tags", timeout=timeout)
    names = []
    for m in payload.get("models") or []:
        if isinstance(m, dict):
            n = str(m.get("name") or m.get("model") or "").strip()
            if n:
                names.append(n)
    return sorted(set(names))


def show_model(base_url: str, model: str, timeout: float) -> dict[str, Any]:
    return http_json(base_url, "POST", "/api/show", {"model": model}, timeout=timeout)


def chat(
    base_url: str,
    model: str,
    messages: list[dict[str, str]],
    *,
    think: bool | None = None,
    keep_alive: Any = None,
    options: dict[str, Any] | None = None,
    format: str | None = None,
    timeout: float = 180.0,
) -> ChatMetrics:
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
    }
    if think is not None:
        body["think"] = think
    if keep_alive is not None:
        body["keep_alive"] = keep_alive
    if options:
        body["options"] = options
    if format:
        body["format"] = format
    t0 = time.perf_counter()
    try:
        payload = http_json(base_url, "POST", "/api/chat", body, timeout=timeout)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        return ChatMetrics(
            ok=False,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            text="",
            reason=f"HTTP {exc.code}: {detail}",
        )
    except Exception as exc:  # noqa: BLE001
        return ChatMetrics(
            ok=False,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            text="",
            reason=str(exc),
        )
    elapsed = (time.perf_counter() - t0) * 1000.0
    msg = payload.get("message") or {}
    text = str(msg.get("content") or "").strip() if isinstance(msg, dict) else ""
    thinking = str(msg.get("thinking") or "").strip() if isinstance(msg, dict) else ""
    eval_count = int(payload.get("eval_count") or 0)
    eval_ns = int(payload.get("eval_duration") or 0)
    tok_s = (eval_count / (eval_ns / 1e9)) if eval_ns > 0 else 0.0
    return ChatMetrics(
        ok=bool(text) or bool(thinking),
        elapsed_ms=elapsed,
        text=text,
        thinking=thinking,
        reason="ok" if text else ("thinking-only" if thinking else "empty"),
        eval_count=eval_count,
        eval_duration_ns=eval_ns,
        prompt_eval_count=int(payload.get("prompt_eval_count") or 0),
        prompt_eval_duration_ns=int(payload.get("prompt_eval_duration") or 0),
        load_duration_ns=int(payload.get("load_duration") or 0),
        total_duration_ns=int(payload.get("total_duration") or 0),
        tok_per_s=tok_s,
        raw=payload,
    )


def _ps_rss_mb(pattern: str) -> float:
    """Sum RSS (KB) for processes whose command line matches pattern."""
    try:
        out = subprocess.check_output(
            ["ps", "-axo", "rss=,command="],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError):
        return 0.0
    total_kb = 0
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        cmd = parts[1]
        if pattern not in cmd:
            continue
        # Skip this benchmark process and grep noise
        if "benchmark_qwen35" in cmd:
            continue
        try:
            total_kb += int(parts[0])
        except ValueError:
            continue
    return total_kb / 1024.0


def sample_mem(label: str) -> MemSample:
    ollama = _ps_rss_mb("ollama")
    # runners often show as "ollama runner" or ggml
    runner = _ps_rss_mb("ollama runner")
    if runner <= 0:
        runner = _ps_rss_mb("/ollama")
    # Avoid double-count: if runner subset of ollama match, report both separately
    note = ""
    try:
        press = subprocess.check_output(
            ["memory_pressure"], text=True, stderr=subprocess.DEVNULL, timeout=5
        )
        # First free/used-ish line
        for ln in press.splitlines()[:4]:
            if ln.strip():
                note = ln.strip()[:160]
                break
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        note = "memory_pressure unavailable"
    return MemSample(
        label=label,
        ollama_rss_mb=round(ollama, 1),
        runner_rss_mb=round(runner, 1),
        total_rss_mb=round(ollama, 1),
        host_note=note,
    )


def detect_always_listening() -> dict[str, Any]:
    try:
        out = subprocess.check_output(
            ["ps", "-axo", "pid=,command="],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError):
        return {"running": False, "note": "ps failed"}
    hits = []
    for line in out.splitlines():
        low = line.lower()
        if any(
            k in low
            for k in (
                "vegalistener",
                "vega-listener",
                "always.?listen",
                "mlx_whisper",
                "listen/worker",
            )
        ):
            hits.append(line.strip()[:200])
    return {
        "running": bool(hits),
        "processes": hits[:8],
        "note": (
            "Sampled existing processes only; benchmark does not start Always Listening."
        ),
    }


def score_fixture(fx: dict[str, Any], text: str) -> dict[str, Any]:
    low = text.lower()
    ok = True
    notes: list[str] = []
    if "json_keys" in fx:
        try:
            cleaned = text.strip()
            fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, re.S | re.I)
            if fence:
                cleaned = fence.group(1)
            obj = json.loads(cleaned)
            for k in fx["json_keys"]:
                if k not in obj or not str(obj.get(k) or "").strip():
                    ok = False
                    notes.append(f"missing key {k}")
            notes.append("json_ok" if ok else "json_bad")
        except json.JSONDecodeError as exc:
            ok = False
            notes.append(f"json_parse:{exc}")
    if "expect" in fx:
        if not re.search(fx["expect"], text, re.I):
            ok = False
            notes.append("expect_miss")
        else:
            notes.append("expect_hit")
    if "forbid" in fx:
        if re.search(fx["forbid"], text, re.I):
            ok = False
            notes.append("forbid_hit")
        else:
            notes.append("forbid_ok")
    if "max_words" in fx:
        words = len(re.findall(r"\S+", text))
        if words > int(fx["max_words"]):
            ok = False
            notes.append(f"too_long:{words}")
        else:
            notes.append(f"words:{words}")
    return {"pass": ok, "notes": notes}


def unload_model(base_url: str, model: str, timeout: float) -> ChatMetrics:
    """keep_alive=0 unloads immediately after a tiny request."""
    return chat(
        base_url,
        model,
        [{"role": "user", "content": "ping"}],
        think=False,
        keep_alive=0,
        options={"num_predict": 1},
        timeout=timeout,
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--config",
        type=Path,
        default=ROOT / "config.toml",
        help="TOML with [context] ollama_model",
    )
    ap.add_argument("--model", default="", help="Override model tag (else config)")
    ap.add_argument("--base-url", default="", help="Override Ollama base URL")
    ap.add_argument("--timeout", type=float, default=0.0, help="HTTP timeout seconds")
    ap.add_argument(
        "--num-ctx",
        type=int,
        default=4096,
        help="Ollama options.num_ctx for generative prompts",
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "docs" / "_qwen35_bench_raw.json",
        help="Raw JSON results path",
    )
    ap.add_argument(
        "--skip-cold-unload",
        action="store_true",
        help="Skip initial unload (warm-only latency)",
    )
    args = ap.parse_args()

    cfg_model, cfg_base, cfg_timeout = load_model_from_config(args.config)
    model = (args.model or cfg_model).strip()
    base_url = _assert_loopback(args.base_url or cfg_base or DEFAULT_BASE_URL)
    timeout = float(args.timeout or cfg_timeout or 180.0)
    options = {"num_ctx": int(args.num_ctx), "temperature": 0.3}

    report = BenchReport(
        host=os.uname().nodename if hasattr(os, "uname") else "unknown",
        model=model,
        base_url=base_url,
        started_at=time.time(),
        always_listening=detect_always_listening(),
    )

    try:
        tags = list_tags(base_url, timeout=min(timeout, 30))
        report.local_tags = tags
        if model not in tags and not any(t.startswith(model) for t in tags):
            report.errors.append(f"model {model!r} not in local tags: {tags}")
            print(json.dumps(asdict(report), indent=2)[:2000])
            return 2
        meta = show_model(base_url, model, timeout=min(timeout, 30))
        report.thinking_meta = meta.get("thinking") or {}
    except Exception as exc:  # noqa: BLE001
        report.errors.append(f"preflight: {exc}")
        args.out.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
        print(f"preflight failed: {exc}", file=sys.stderr)
        return 2

    report.memory.append(sample_mem("before_load"))

    if not args.skip_cold_unload:
        print("Unloading model for cold start…", flush=True)
        unload_model(base_url, model, timeout=timeout)
        time.sleep(2.0)
        report.memory.append(sample_mem("after_unload_pre_cold"))

    warm_prompt = [
        {
            "role": "system",
            "content": "Reply with exactly one short word.",
        },
        {"role": "user", "content": "ping"},
    ]

    print("Cold chat (think=false)…", flush=True)
    cold = chat(
        base_url,
        model,
        warm_prompt,
        think=False,
        keep_alive="10m",
        options={**options, "num_predict": 8},
        timeout=timeout,
    )
    report.latency["cold_think_false"] = {
        "elapsed_ms": round(cold.elapsed_ms, 1),
        "tok_per_s": round(cold.tok_per_s, 2),
        "eval_count": cold.eval_count,
        "load_duration_ms": round(cold.load_duration_ns / 1e6, 1),
        "ok": cold.ok,
        "reason": cold.reason,
        "text": cold.text[:200],
    }
    report.memory.append(sample_mem("after_cold_load"))

    print("Warm chat (think=false)…", flush=True)
    warms = []
    for i in range(3):
        w = chat(
            base_url,
            model,
            warm_prompt,
            think=False,
            keep_alive="10m",
            options={**options, "num_predict": 8},
            timeout=timeout,
        )
        warms.append(w)
        print(f"  warm[{i}] {w.elapsed_ms:.0f}ms {w.tok_per_s:.1f} tok/s", flush=True)
    report.latency["warm_think_false"] = [
        {
            "elapsed_ms": round(w.elapsed_ms, 1),
            "tok_per_s": round(w.tok_per_s, 2),
            "eval_count": w.eval_count,
            "ok": w.ok,
            "text": w.text[:120],
        }
        for w in warms
    ]
    if warms:
        report.latency["warm_think_false_mean_ms"] = round(
            sum(w.elapsed_ms for w in warms) / len(warms), 1
        )
        report.latency["warm_think_false_mean_tok_s"] = round(
            sum(w.tok_per_s for w in warms) / len(warms), 2
        )

    # Reasoning on vs off (same prompt)
    think_prompt = [
        {
            "role": "system",
            "content": "Answer with a single integer only.",
        },
        {"role": "user", "content": "How many letter r are in the word strawberry?"
        },
    ]
    print("Think compare…", flush=True)
    t_off = chat(
        base_url,
        model,
        think_prompt,
        think=False,
        keep_alive="10m",
        options=options,
        timeout=timeout,
    )
    t_on = chat(
        base_url,
        model,
        think_prompt,
        think=True,
        keep_alive="10m",
        options=options,
        timeout=timeout,
    )
    report.think_compare = {
        "meta": report.thinking_meta,
        "off": {
            "elapsed_ms": round(t_off.elapsed_ms, 1),
            "tok_per_s": round(t_off.tok_per_s, 2),
            "eval_count": t_off.eval_count,
            "text": t_off.text[:200],
            "thinking_chars": len(t_off.thinking),
        },
        "on": {
            "elapsed_ms": round(t_on.elapsed_ms, 1),
            "tok_per_s": round(t_on.tok_per_s, 2),
            "eval_count": t_on.eval_count,
            "text": t_on.text[:200],
            "thinking_chars": len(t_on.thinking),
            "thinking_preview": t_on.thinking[:240],
        },
    }

    print("Quality fixtures…", flush=True)
    for fx in FIXTURES:
        msgs = [
            {"role": "system", "content": fx["system"]},
            {"role": "user", "content": fx["user"]},
        ]
        fmt = "json" if "json_keys" in fx else None
        m = chat(
            base_url,
            model,
            msgs,
            think=False,
            keep_alive="10m",
            options=options,
            format=fmt,
            timeout=timeout,
        )
        scored = score_fixture(fx, m.text)
        entry = {
            "id": fx["id"],
            "lang": fx.get("lang"),
            "ok": m.ok,
            "elapsed_ms": round(m.elapsed_ms, 1),
            "tok_per_s": round(m.tok_per_s, 2),
            "eval_count": m.eval_count,
            "pass": scored["pass"],
            "score_notes": scored["notes"],
            "text": m.text[:800],
        }
        report.fixtures.append(entry)
        status = "PASS" if scored["pass"] and m.ok else "FAIL"
        print(
            f"  [{status}] {fx['id']}: {m.elapsed_ms:.0f}ms "
            f"{m.tok_per_s:.1f} tok/s notes={scored['notes']}",
            flush=True,
        )

    report.memory.append(sample_mem("warm_loaded"))

    print("keep_alive unload…", flush=True)
    before = sample_mem("before_keep_alive_0")
    unload = unload_model(base_url, model, timeout=timeout)
    time.sleep(3.0)
    after = sample_mem("after_keep_alive_0")
    report.keep_alive = {
        "request_ok": unload.ok or unload.reason in ("ok", "empty", "thinking-only"),
        "elapsed_ms": round(unload.elapsed_ms, 1),
        "reason": unload.reason,
        "rss_before_mb": before.total_rss_mb,
        "rss_after_mb": after.total_rss_mb,
        "rss_delta_mb": round(after.total_rss_mb - before.total_rss_mb, 1),
        "note": "keep_alive=0 should unload weights; RSS drop confirms idle reclaim.",
    }
    report.memory.append(before)
    report.memory.append(after)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    # dataclasses → dict (MemSample etc.)
    payload = asdict(report)
    args.out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nWrote {args.out}", flush=True)

    passed = sum(1 for f in report.fixtures if f.get("pass"))
    print(
        f"Fixtures {passed}/{len(report.fixtures)} pass | "
        f"cold={report.latency.get('cold_think_false', {}).get('elapsed_ms')}ms | "
        f"warm_mean={report.latency.get('warm_think_false_mean_ms')}ms | "
        f"tok/s={report.latency.get('warm_think_false_mean_tok_s')}",
        flush=True,
    )
    return 0 if not report.errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
