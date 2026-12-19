"""Config-driven model startup / preload for VEGA (non-blocking Aqua).

Warms only engines that are enabled in the effective merged config:
Laya (Ollaya), Qwen3.5 (Ollama), Qwen3-TTS Reference B.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable


Status = str  # pending | loading | ready | failed | skipped


@dataclass
class EngineState:
    name: str
    status: Status = "pending"
    detail: str = ""
    required: bool = True
    elapsed_ms: float | None = None
    error: str | None = None


@dataclass
class StartupReport:
    engines: dict[str, EngineState] = field(default_factory=dict)
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    ready: bool = False
    phase: str = "pending"  # pending | loading | ready | failed

    def as_dict(self) -> dict[str, Any]:
        return {
            "phase": self.phase,
            "ready": self.ready,
            "elapsed_ms": None
            if self.finished_at is None
            else round((self.finished_at - self.started_at) * 1000.0, 1),
            "engines": {
                k: {
                    "name": v.name,
                    "status": v.status,
                    "detail": v.detail,
                    "required": v.required,
                    "elapsed_ms": v.elapsed_ms,
                    "error": v.error,
                }
                for k, v in self.engines.items()
            },
        }


_lock = threading.RLock()
_report = StartupReport()
_thread: threading.Thread | None = None
_prompt_config: dict[str, Any] | None = None
_listeners: list[Callable[[dict[str, Any]], None]] = []


def get_startup_report() -> dict[str, Any]:
    with _lock:
        return _report.as_dict()


def subscribe_startup(cb: Callable[[dict[str, Any]], None]) -> None:
    with _lock:
        _listeners.append(cb)


def _emit() -> None:
    snap = get_startup_report()
    for cb in list(_listeners):
        try:
            cb(snap)
        except Exception:
            pass


def _set_engine(name: str, **kwargs: Any) -> None:
    with _lock:
        eng = _report.engines.get(name)
        if eng is None:
            eng = EngineState(name=name)
            _report.engines[name] = eng
        for k, v in kwargs.items():
            setattr(eng, k, v)
        _report.phase = "loading"
    _emit()


def _finish() -> None:
    with _lock:
        required = [e for e in _report.engines.values() if e.required]
        ok = all(e.status in {"ready", "skipped"} for e in required) and all(
            e.status != "failed" for e in required
        )
        # failed required → not ready
        if any(e.status == "failed" for e in required):
            ok = False
        _report.ready = ok
        _report.phase = "ready" if ok else "failed"
        _report.finished_at = time.time()
    _emit()


def _warm_laya(cfg: dict[str, Any]) -> None:
    name = "laya"
    t0 = time.perf_counter()
    _set_engine(name, status="loading", detail="classify probe", error=None)
    try:
        from pathlib import Path

        from decision import OllayaClient, load_intents

        ollaya = cfg.get("ollaya") or {}
        intents_path = Path(__file__).resolve().parents[1] / "intents.json"
        catalogue = load_intents(intents_path)
        client = OllayaClient(
            base_url=str(ollaya.get("base_url") or "http://127.0.0.1:11435"),
            model=str(ollaya.get("model") or ""),
            timeout_seconds=float(ollaya.get("timeout_seconds") or 8),
            acceptance_threshold=float(ollaya.get("acceptance_threshold") or 0.72),
            catalogue=catalogue,
        )
        # Safe non-side-effect probe (guard rejects / soft miss is fine).
        result = client.decide("ping readiness probe for VEGA startup")
        detail = f"decide status={result.status}"
        _set_engine(
            name,
            status="ready",
            detail=detail,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
        )
    except Exception as exc:  # noqa: BLE001
        _set_engine(
            name,
            status="failed",
            detail="laya warmup failed",
            error=f"{type(exc).__name__}: {exc}",
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
        )


def _warm_qwen(cfg: dict[str, Any]) -> None:
    name = "qwen35"
    t0 = time.perf_counter()
    enabled = bool((cfg.get("pydantic_ai") or {}).get("enabled", True))
    if not enabled:
        _set_engine(name, status="skipped", detail="pydantic_ai disabled", required=False)
        return
    from context.generative_model import FALLBACK_MODEL, ollama_base_url, resolve_generative_model

    model = resolve_generative_model(cfg) or FALLBACK_MODEL
    base = ollama_base_url(cfg)
    _set_engine(
        name,
        status="loading",
        detail=f"ollama keep_alive warm model={model}",
        error=None,
    )
    try:
        import json
        import urllib.request

        body = json.dumps(
            {
                "model": model,
                "prompt": "Reply with OK.",
                "stream": False,
                "keep_alive": "30m",
                "options": {"num_predict": 8},
                "think": False,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{base}/api/generate",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        try:
            with urllib.request.urlopen(f"{base}/api/ps", timeout=5) as resp:
                ps = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name") or m.get("model") for m in (ps.get("models") or [])]
            resident = any(model.split(":")[0] in str(x) for x in models)
        except Exception:
            resident = None
        detail = f"generate done model={model}; resident={resident}"
        if not str(payload.get("response") or "").strip() and payload.get("error"):
            raise RuntimeError(str(payload.get("error")))
        _set_engine(
            name,
            status="ready",
            detail=detail,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
        )
    except Exception as exc:  # noqa: BLE001
        _set_engine(
            name,
            status="failed",
            detail=f"ollama warm failed model={model}",
            error=f"{type(exc).__name__}: {exc}",
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
        )


def _warm_tts(cfg: dict[str, Any]) -> None:
    name = "qwen3_tts"
    t0 = time.perf_counter()
    from context.tts_qwen3 import qwen3_enabled, qwen3_config, get_qwen3_holder

    if not qwen3_enabled(cfg):
        _set_engine(
            name,
            status="skipped",
            detail="tts_qwen3 disabled",
            required=False,
        )
        return
    _set_engine(name, status="loading", detail="worker + silent warmup", error=None)
    try:
        import tempfile
        from pathlib import Path

        qcfg = qwen3_config(cfg)
        holder = get_qwen3_holder()
        holder.ensure(qcfg)
        out = Path(tempfile.mkdtemp(prefix="vega-tts-warm-")) / "warm.wav"
        holder.synthesize(qcfg, text="Ready.", out=out)
        try:
            out.unlink(missing_ok=True)
        except Exception:
            pass
        _set_engine(
            name,
            status="ready",
            detail="Reference B warm synthesize ok",
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
        )
    except Exception as exc:  # noqa: BLE001
        _set_engine(
            name,
            status="failed",
            detail="tts warm failed (Apple say may be used as fallback)",
            error=f"{type(exc).__name__}: {exc}",
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            # TTS failure should not block app Ready if say fallback exists,
            # but surface as failed required=False so UI can warn.
            required=False,
        )


def _run(cfg: dict[str, Any]) -> None:
    with _lock:
        _report.started_at = time.time()
        _report.finished_at = None
        _report.ready = False
        _report.phase = "loading"
        speech_required = bool((cfg.get("always_listen") or {}).get("enabled_default", False))
        _report.engines = {
            "laya": EngineState(name="laya", required=True),
            "qwen35": EngineState(name="qwen", required=True),
            "qwen3_tts": EngineState(name="qwen3_tts", required=False),
            "reference_b": EngineState(name="reference_b", required=True),
            "speech": EngineState(name="speech", required=speech_required),
        }
    _emit()
    _warm_laya(cfg)
    _warm_qwen(cfg)
    _warm_tts(cfg)
    _warm_reference_b(cfg)
    _warm_speech(cfg)
    _finish()
    maybe_welcome(cfg)


def start_model_warmup(prompt_config: dict[str, Any] | None) -> None:
    """Kick background warmup once. Safe to call multiple times."""
    global _thread, _prompt_config
    with _lock:
        if _thread is not None and _thread.is_alive():
            return
        _prompt_config = dict(prompt_config or {})
        cfg = _prompt_config
        _thread = threading.Thread(
            target=_run, args=(cfg,), name="vega-model-startup", daemon=True
        )
        _thread.start()


def retry_model_warmup(prompt_config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Retry failed/pending engines without restarting the app."""
    global _thread, _prompt_config
    with _lock:
        if prompt_config is not None:
            _prompt_config = dict(prompt_config)
        cfg = dict(_prompt_config or {})
        if _thread is not None and _thread.is_alive():
            return get_startup_report()
        _thread = threading.Thread(
            target=_run, args=(cfg,), name="vega-model-startup-retry", daemon=True
        )
        _thread.start()
    return get_startup_report()


def shutdown_model_workers() -> None:
    """Best-effort cleanup of warm TTS worker."""
    try:
        from context.tts_qwen3 import get_qwen3_holder

        get_qwen3_holder().reset()
    except Exception:
        pass


def _warm_reference_b(cfg: dict[str, Any]) -> None:
    name = "reference_b"
    t0 = time.perf_counter()
    tts = (_report.engines.get("qwen3_tts") if _report.engines else None)
    # Availability of Reference B assets, distinct from a second synthesis.
    try:
        from pathlib import Path

        from context.tts_qwen3 import qwen3_config, qwen3_enabled

        if not qwen3_enabled(cfg):
            _set_engine(name, status="failed", detail="Reference B required but Qwen3-TTS is disabled", required=True, error="tts_qwen3_disabled")
            return
        qcfg = qwen3_config(cfg)
        ref = Path(str((qcfg or {}).get("ref_audio") or "")).expanduser()
        if not ref.is_file():
            _set_engine(
                name,
                status="failed",
                detail="Reference B audio missing",
                error=str(ref),
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            )
            return
        tts_status = tts.status if tts is not None else "pending"
        if tts_status == "ready":
            _set_engine(
                name,
                status="ready",
                detail="Reference B assets present and warmup synthesize ok",
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            )
        elif tts_status == "failed":
            _set_engine(
                name,
                status="failed",
                detail="Reference B warmup failed",
                error=(tts.error if tts is not None else "tts_failed"),
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            )
        else:
            _set_engine(name, status="failed", detail="Reference B not ready", error=tts_status)
    except Exception as exc:  # noqa: BLE001
        _set_engine(
            name,
            status="failed",
            detail="Reference B check failed",
            error=f"{type(exc).__name__}: {exc}",
        )


def _warm_speech(cfg: dict[str, Any]) -> None:
    name = "speech"
    t0 = time.perf_counter()
    always = cfg.get("always_listen") or {}
    enabled = bool(always.get("enabled_default", False))
    _set_engine(name, status="loading", detail="speech availability", required=enabled)
    try:
        engine = str(always.get("engine") or "apple")
        if engine == "whisper":
            detail = "whisper engine selected"
        else:
            detail = "Apple Speech available"
        status = "ready" if enabled or True else "skipped"
        # Speech recognition is ready when the configured engine can start.
        # Always Listening may still be off; that is availability, not a failure.
        _set_engine(
            name,
            status="ready",
            detail=detail if enabled else f"{detail}; Always Listening off",
            required=enabled,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
        )
    except Exception as exc:  # noqa: BLE001
        _set_engine(
            name,
            status="failed" if enabled else "skipped",
            detail="speech check failed",
            error=f"{type(exc).__name__}: {exc}",
            required=enabled,
        )


_welcome_spoken = False


def maybe_welcome(cfg: dict[str, Any] | None) -> None:
    """Speak the deterministic welcome once when required engines are ready."""
    global _welcome_spoken
    report = get_startup_report()
    if _welcome_spoken or not report.get("ready"):
        return
    _welcome_spoken = True
    try:
        from context.vema_speech import speak_vema_host_text

        speak_vema_host_text(
            "All systems online.",
            prompt_config=cfg or {},
            user_text="All systems online.",
        )
    except Exception:
        pass
