"""Experimental DOOM VEGA RVC TTS adapter (English only).

Isolated from production imports until explicitly enabled via ``[tts_rvc]``.
Spanish always uses native macOS ``say``. Failures fall back to ``say`` once
(no duplicated playback).

RVC inference runs in a warm subprocess using the Voice Lab MLX ``.venv``
(Python 3.11), so VEGA's own venv is never polluted with MLX/numpy ABI mixes.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from context.tts_local import LocalTTSBackend, detect_speech_language

DEFAULT_CACHE = Path.home() / "Library/Caches/vega-voice-lab"
DEFAULT_MODEL = DEFAULT_CACHE / "models/Vega_unpacked/Vega.pth"
DEFAULT_INDEX = (
    DEFAULT_CACHE / "models/Vega_unpacked/added_IVF694_Flat_nprobe_1_Vega_v2.index"
)
DEFAULT_RVC_ROOT = DEFAULT_CACHE / "rvc-mlx-realtime"
DEFAULT_EN_SOURCE_VOICE = "Daniel"
# Prosody B (human-approved): macOS say -r 160 for EN→RVC source only.
DEFAULT_EN_SAY_RATE = 160

_WORKER_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "rvc_warm_worker.py"


def rvc_enabled(prompt_config: dict[str, Any] | None = None) -> bool:
    env = (os.environ.get("VEGA_TTS_RVC") or "").strip().casefold()
    if env in {"1", "true", "yes", "on"}:
        return True
    if env in {"0", "false", "no", "off"}:
        return False
    if isinstance(prompt_config, dict):
        block = prompt_config.get("tts_rvc")
        if isinstance(block, dict) and "enabled" in block:
            return bool(block.get("enabled"))
    return False


def rvc_config(prompt_config: dict[str, Any] | None = None) -> dict[str, Any]:
    block: dict[str, Any] = {}
    if isinstance(prompt_config, dict) and isinstance(prompt_config.get("tts_rvc"), dict):
        block = dict(prompt_config["tts_rvc"])
    model = block.get("model_path") or str(DEFAULT_MODEL)
    index = block.get("index_path") or str(DEFAULT_INDEX)
    root = block.get("rvc_root") or str(DEFAULT_RVC_ROOT)
    return {
        "enabled": rvc_enabled(prompt_config),
        "model_path": str(Path(model).expanduser()),
        "index_path": str(Path(index).expanduser()),
        "rvc_root": str(Path(root).expanduser()),
        "voice_en_source": str(
            block.get("voice_en_source") or DEFAULT_EN_SOURCE_VOICE
        ),
        "say_rate_en": int(
            block["say_rate_en"]
            if block.get("say_rate_en") is not None
            else DEFAULT_EN_SAY_RATE
        ),
        "pitch": int(block.get("pitch", 0) or 0),
        "index_rate": float(block.get("index_rate", 0.5) or 0.5),
        "protect": float(block.get("protect", 0.5) or 0.5),
        "filter_radius": int(block.get("filter_radius", 3) or 3),
        "f0_method": str(block.get("f0_method") or "rmvpe"),
        "fp16": bool(block.get("fp16", True)),
        "keep_warm": bool(block.get("keep_warm", True)),
    }


def _rvc_python(rvc_root: Path) -> Path:
    cand = rvc_root / ".venv" / "bin" / "python"
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"missing RVC venv python: {cand}")


class RvcEngineHolder:
    """One warm MLX RVC engine hosted in a dedicated subprocess."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._proc: subprocess.Popen[str] | None = None
        self._cfg_key: tuple[Any, ...] | None = None
        self._load_error: str | None = None
        self.last_load_s: float | None = None
        self.last_convert_s: float | None = None

    def reset(self) -> None:
        with self._lock:
            self._stop_worker_unlocked()
            self._cfg_key = None
            self._load_error = None

    def _stop_worker_unlocked(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None and proc.stdin:
                proc.stdin.write(json.dumps({"op": "shutdown"}) + "\n")
                proc.stdin.flush()
                proc.wait(timeout=3)
        except Exception:
            pass
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _rpc(self, payload: dict[str, Any], *, timeout: float = 600.0) -> dict[str, Any]:
        proc = self._proc
        if proc is None or proc.poll() is not None or proc.stdin is None or proc.stdout is None:
            raise RuntimeError("RVC worker not running")
        proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        proc.stdin.flush()
        # Blocking read; SpeechQueue worker thread only — never Aqua UI.
        deadline = time.perf_counter() + timeout
        while time.perf_counter() < deadline:
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError("RVC worker exited unexpectedly")
            line = line.strip()
            if not line:
                continue
            return json.loads(line)
        raise TimeoutError(f"RVC worker timeout after {timeout}s")

    def _start_worker(self, cfg: dict[str, Any]) -> None:
        rvc_root = Path(cfg["rvc_root"])
        py = _rvc_python(rvc_root)
        worker = _WORKER_SCRIPT
        if not worker.is_file():
            raise FileNotFoundError(f"missing RVC worker script: {worker}")
        env = os.environ.copy()
        # Prefer package from rvc_root checkout.
        pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(rvc_root) + (os.pathsep + pp if pp else "")
        self._proc = subprocess.Popen(
            [str(py), str(worker)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(rvc_root),
            env=env,
        )
        # Health check
        pong = self._rpc({"op": "ping"}, timeout=30.0)
        if not pong.get("ok"):
            raise RuntimeError(f"RVC worker ping failed: {pong}")

    def ensure(self, cfg: dict[str, Any]) -> None:
        key = (
            cfg["model_path"],
            cfg["index_path"],
            cfg["f0_method"],
            cfg["fp16"],
        )
        with self._lock:
            if self._proc is not None and self._cfg_key == key and self._proc.poll() is None:
                return
            if self._load_error and self._cfg_key == key:
                raise RuntimeError(self._load_error)
            model = Path(cfg["model_path"])
            if not model.is_file():
                self._load_error = f"missing RVC model: {model}"
                self._cfg_key = key
                raise FileNotFoundError(self._load_error)
            rvc_root = Path(cfg["rvc_root"])
            if not (rvc_root / "rvc_mlx_rt").is_dir():
                self._load_error = f"missing RVC runtime: {rvc_root}"
                self._cfg_key = key
                raise FileNotFoundError(self._load_error)
            self._stop_worker_unlocked()
            t0 = time.perf_counter()
            try:
                self._start_worker(cfg)
                resp = self._rpc(
                    {
                        "op": "ensure",
                        "model_path": cfg["model_path"],
                        "index_path": cfg["index_path"]
                        if Path(cfg["index_path"]).is_file()
                        else "",
                        "f0_method": cfg["f0_method"],
                        "fp16": bool(cfg["fp16"]),
                    },
                    timeout=600.0,
                )
                if not resp.get("ok"):
                    raise RuntimeError(resp.get("error") or "ensure failed")
            except Exception as exc:  # noqa: BLE001
                self._load_error = f"{type(exc).__name__}: {exc}"
                self._cfg_key = key
                self._stop_worker_unlocked()
                raise
            self.last_load_s = float(resp.get("load_s") or (time.perf_counter() - t0))
            self._cfg_key = key
            self._load_error = None

    def convert_file(self, cfg: dict[str, Any], *, inp: Path, out: Path) -> float:
        with self._lock:
            self.ensure(cfg)
            t0 = time.perf_counter()
            resp = self._rpc(
                {
                    "op": "convert",
                    "inp": str(inp),
                    "out": str(out),
                    "pitch": int(cfg["pitch"]),
                    "f0_method": cfg["f0_method"],
                    "index_rate": float(cfg["index_rate"]),
                    "protect": float(cfg["protect"]),
                    "filter_radius": int(cfg["filter_radius"]),
                },
                timeout=300.0,
            )
            if not resp.get("ok"):
                raise RuntimeError(resp.get("error") or "convert failed")
            self.last_convert_s = float(resp.get("convert_s") or (time.perf_counter() - t0))
            return float(self.last_convert_s)


_holder: RvcEngineHolder | None = None
_holder_lock = threading.Lock()


def get_rvc_holder() -> RvcEngineHolder:
    global _holder
    with _holder_lock:
        if _holder is None:
            _holder = RvcEngineHolder()
        return _holder


def reset_rvc_for_tests() -> None:
    get_rvc_holder().reset()


def _say_to_wav(*, text: str, voice: str | None, rate: int | None, out_wav: Path) -> None:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    aiff = out_wav.with_suffix(".aiff")
    cmd = ["say"]
    if voice:
        cmd.extend(["-v", voice])
    if rate is not None:
        cmd.extend(["-r", str(int(rate))])
    cmd.extend(["-o", str(aiff), text])
    subprocess.run(cmd, check=True, capture_output=True)
    subprocess.run(
        ["afconvert", "-f", "WAVE", "-d", "LEI16@48000", str(aiff), str(out_wav)],
        check=True,
        capture_output=True,
    )
    aiff.unlink(missing_ok=True)


class DoomRvcBackend:
    """EN → say→RVC→afplay; ES → native say. Safe fallback to say."""

    name = "doom_vega_rvc"

    def __init__(
        self,
        *,
        cfg: dict[str, Any],
        voice: str | None = None,
        rate: int | None = None,
        voice_en_source: str | None = None,
        voice_es: str | None = None,
    ) -> None:
        self.cfg = cfg
        # EN RVC always uses Prosody B rate from [tts_rvc] (default 160).
        # Spanish native say keeps the scheduler/global rate (may be None).
        self.rate_en = int(cfg.get("say_rate_en") or DEFAULT_EN_SAY_RATE)
        self.rate_es = rate
        self.rate = self.rate_en  # back-compat for tests/snapshots
        self.voice_en_source = (
            voice_en_source or cfg.get("voice_en_source") or DEFAULT_EN_SOURCE_VOICE
        )
        self.voice_es = voice_es
        self.voice = voice  # display / resolve hint
        self._say_en = LocalTTSBackend(voice=self.voice_en_source, rate=self.rate_en)
        self._say_es = LocalTTSBackend(voice=voice_es or voice, rate=self.rate_es)
        self._play_lock = threading.RLock()
        self._play_proc: subprocess.Popen[Any] | None = None
        self._holder = get_rvc_holder()
        self._tmpdir = Path(tempfile.mkdtemp(prefix="vega-rvc-"))
        self.last_path: str = "say"
        self.last_error: str | None = None

    def available(self) -> bool:
        return self._say_en.available()

    def stop(self) -> None:
        self._say_en.stop()
        self._say_es.stop()
        with self._play_lock:
            proc = self._play_proc
            self._play_proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _play_wav(self, path: Path, *, cancel_event: threading.Event | None) -> bool:
        if not path.is_file():
            return False
        player = shutil.which("afplay")
        if not player:
            return False
        self.stop()
        try:
            proc = subprocess.Popen(
                [player, str(path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            return False
        with self._play_lock:
            self._play_proc = proc
        while True:
            if cancel_event is not None and cancel_event.is_set():
                self.stop()
                return False
            rc = proc.poll()
            if rc is not None:
                with self._play_lock:
                    if self._play_proc is proc:
                        self._play_proc = None
                return rc == 0
            time.sleep(0.05)

    def speak(self, text: str, *, cancel_event: threading.Event | None = None) -> bool:
        cleaned = (text or "").strip()
        if not cleaned or not self.available():
            return False
        lang = detect_speech_language(cleaned)
        if lang != "en":
            self.last_path = "say_es"
            return self._say_es.speak(cleaned, cancel_event=cancel_event)

        src = self._tmpdir / f"src_{int(time.time() * 1000)}.wav"
        dst = self._tmpdir / f"rvc_{int(time.time() * 1000)}.wav"
        try:
            _say_to_wav(
                text=cleaned,
                voice=self.voice_en_source,
                rate=self.rate_en,
                out_wav=src,
            )
            if cancel_event is not None and cancel_event.is_set():
                return False
            self._holder.convert_file(self.cfg, inp=src, out=dst)
            if cancel_event is not None and cancel_event.is_set():
                return False
            ok = self._play_wav(dst, cancel_event=cancel_event)
            self.last_path = "rvc_en"
            self.last_error = None
            return ok
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"{type(exc).__name__}: {exc}"
            self.last_path = "say_fallback"
            return self._say_en.speak(cleaned, cancel_event=cancel_event)
        finally:
            src.unlink(missing_ok=True)
            dst.unlink(missing_ok=True)


def make_tts_backend(
    *,
    prompt_config: dict[str, Any] | None,
    voice: str | None,
    rate: int | None,
    voice_en: str | None,
    voice_es: str | None,
) -> LocalTTSBackend | DoomRvcBackend:
    """Factory used by SpeechScheduler. RVC deps load only when enabled."""
    if not rvc_enabled(prompt_config):
        return LocalTTSBackend(voice=voice, rate=rate)
    cfg = rvc_config(prompt_config)
    en_source = cfg.get("voice_en_source") or voice_en or DEFAULT_EN_SOURCE_VOICE
    # rate arg is only for Spanish / non-RVC paths; EN uses cfg say_rate_en.
    return DoomRvcBackend(
        cfg=cfg,
        voice=voice,
        rate=rate,
        voice_en_source=en_source,
        voice_es=voice_es or voice,
    )
