"""Experimental native Qwen3-TTS adapter (English only).

Opt-in via ``[tts_qwen3]`` / ``VEGA_TTS_QWEN3``. Spanish always uses native
macOS ``say``. English failures fall back once to DOOM RVC (Voice A + Prosody B)
when available, else plain ``say``. Never plays twice for the same chunk.

Inference runs in a warm subprocess using the Voice Lab qwen3-tts MLX venv so
VEGA's own interpreter is not polluted. Idle unload reclaims MLX memory.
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
DEFAULT_MODEL_ID = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit"
# 0.0.108 default: approved Reference B (excerpt_01 trimmed @ 13.100s).
# Original excerpt_01 remains on disk for rollback; stable 0.0.106 still uses it.
DEFAULT_REF_WAV = DEFAULT_CACHE / "refs/excerpt_01b_v1.wav"
DEFAULT_REF_TXT = DEFAULT_CACHE / "refs/excerpt_01b_v1.txt"
DEFAULT_PYTHON = DEFAULT_CACHE / "qwen3-tts/env/.venv/bin/python"
DEFAULT_IDLE_UNLOAD_S = 120.0

_WORKER_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "qwen3_tts_warm_worker.py"


def qwen3_enabled(prompt_config: dict[str, Any] | None = None) -> bool:
    env = (os.environ.get("VEGA_TTS_QWEN3") or "").strip().casefold()
    if env in {"1", "true", "yes", "on"}:
        return True
    if env in {"0", "false", "no", "off"}:
        return False
    if isinstance(prompt_config, dict):
        block = prompt_config.get("tts_qwen3")
        if isinstance(block, dict) and "enabled" in block:
            return bool(block.get("enabled"))
    return False


def qwen3_config(prompt_config: dict[str, Any] | None = None) -> dict[str, Any]:
    block: dict[str, Any] = {}
    if isinstance(prompt_config, dict) and isinstance(prompt_config.get("tts_qwen3"), dict):
        block = dict(prompt_config["tts_qwen3"])
    ref_wav = block.get("ref_audio") or str(DEFAULT_REF_WAV)
    ref_txt_path = block.get("ref_text_path") or str(DEFAULT_REF_TXT)
    ref_text = block.get("ref_text")
    if not ref_text:
        p = Path(str(ref_txt_path)).expanduser()
        ref_text = p.read_text(encoding="utf-8").strip() if p.is_file() else ""
    py = block.get("python_path") or str(DEFAULT_PYTHON)
    return {
        "enabled": qwen3_enabled(prompt_config),
        "model_id": str(block.get("model_id") or DEFAULT_MODEL_ID),
        "ref_audio": str(Path(ref_wav).expanduser()),
        "ref_text": str(ref_text or ""),
        "ref_text_path": str(Path(str(ref_txt_path)).expanduser()),
        "python_path": str(Path(py).expanduser()),
        "temperature": float(block.get("temperature", 0.3) or 0.3),
        "repetition_penalty": float(block.get("repetition_penalty", 1.3) or 1.3),
        "keep_warm": bool(block.get("keep_warm", True)),
        "idle_unload_s": float(
            block["idle_unload_s"]
            if block.get("idle_unload_s") is not None
            else DEFAULT_IDLE_UNLOAD_S
        ),
        "fallback_rvc": bool(block.get("fallback_rvc", True)),
    }


class Qwen3EngineHolder:
    """One warm Qwen3-TTS model hosted in a dedicated subprocess."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._proc: subprocess.Popen[str] | None = None
        self._cfg_key: tuple[Any, ...] | None = None
        self._load_error: str | None = None
        self._last_used = 0.0
        self._idle_timer: threading.Timer | None = None
        self._idle_unload_s = DEFAULT_IDLE_UNLOAD_S
        self.last_load_s: float | None = None
        self.last_gen_s: float | None = None
        self.last_mlx: dict[str, Any] | None = None
        self.last_mem_note: str | None = None

    def reset(self) -> None:
        with self._lock:
            self._cancel_idle_timer_unlocked()
            self._stop_worker_unlocked()
            self._cfg_key = None
            self._load_error = None

    def _cancel_idle_timer_unlocked(self) -> None:
        t = self._idle_timer
        self._idle_timer = None
        if t is not None:
            try:
                t.cancel()
            except Exception:
                pass

    def _arm_idle_timer_unlocked(self) -> None:
        self._cancel_idle_timer_unlocked()
        if self._idle_unload_s <= 0 or self._proc is None:
            return

        def _fire() -> None:
            with self._lock:
                if self._proc is None:
                    return
                idle_for = time.time() - self._last_used
                if idle_for + 0.05 < self._idle_unload_s:
                    # Reschedule remainder.
                    remain = max(0.1, self._idle_unload_s - idle_for)
                    self._idle_timer = threading.Timer(remain, _fire)
                    self._idle_timer.daemon = True
                    self._idle_timer.start()
                    return
                try:
                    self._request_unlocked({"op": "unload"}, timeout=60)
                except Exception:
                    pass
                self._stop_worker_unlocked()
                self._cfg_key = None
                self.last_mem_note = "idle_unload"

        self._idle_timer = threading.Timer(self._idle_unload_s, _fire)
        self._idle_timer.daemon = True
        self._idle_timer.start()

    def _stop_worker_unlocked(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None and proc.stdin:
                proc.stdin.write(json.dumps({"op": "shutdown"}) + "\n")
                proc.stdin.flush()
                proc.wait(timeout=5)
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

    def _spawn_unlocked(self, python_path: str) -> None:
        self._stop_worker_unlocked()
        py = Path(python_path)
        if not py.is_file():
            raise FileNotFoundError(f"missing qwen3 python: {py}")
        if not _WORKER_SCRIPT.is_file():
            raise FileNotFoundError(f"missing worker: {_WORKER_SCRIPT}")
        self._proc = subprocess.Popen(
            [str(py), "-u", str(_WORKER_SCRIPT)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )

    def _request_unlocked(self, msg: dict[str, Any], *, timeout: float) -> dict[str, Any]:
        import select

        proc = self._proc
        if proc is None or proc.poll() is not None or proc.stdin is None or proc.stdout is None:
            raise RuntimeError("qwen3_worker_not_running")
        proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        proc.stdin.flush()
        deadline = time.time() + timeout
        buf = ""
        while time.time() < deadline:
            if proc.poll() is not None:
                err = ""
                try:
                    err = (proc.stderr.read() if proc.stderr else "") or ""
                except Exception:
                    pass
                raise RuntimeError(f"qwen3_worker_exited:{err[-400:]}")
            ready, _, _ = select.select([proc.stdout], [], [], 0.25)
            if not ready:
                continue
            chunk = proc.stdout.readline()
            if not chunk:
                continue
            line = chunk.strip()
            if not line:
                continue
            # Model loaders may print banners to stdout; skip non-JSON.
            if not (line.startswith("{") and line.endswith("}")):
                continue
            try:
                return json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"qwen3_bad_reply:{exc}: {line[:200]}") from exc
        raise TimeoutError(f"qwen3_worker_timeout:{msg.get('op')}")

    def ensure(self, cfg: dict[str, Any]) -> None:
        key = (cfg["model_id"], cfg["python_path"])
        with self._lock:
            self._idle_unload_s = float(cfg.get("idle_unload_s") or DEFAULT_IDLE_UNLOAD_S)
            if self._proc is not None and self._cfg_key == key and self._proc.poll() is None:
                # Touch warm
                reply = self._request_unlocked(
                    {"op": "ensure", "model_id": cfg["model_id"]}, timeout=600
                )
                if not reply.get("ok"):
                    self._load_error = str(reply.get("error"))
                    raise RuntimeError(self._load_error)
                self.last_load_s = float(reply.get("load_s") or 0.0)
                self.last_mlx = reply.get("mlx") if isinstance(reply.get("mlx"), dict) else None
                self._last_used = time.time()
                if cfg.get("keep_warm", True):
                    self._arm_idle_timer_unlocked()
                return
            self._spawn_unlocked(cfg["python_path"])
            self._cfg_key = key
            reply = self._request_unlocked(
                {"op": "ensure", "model_id": cfg["model_id"]}, timeout=600
            )
            if not reply.get("ok"):
                self._load_error = str(reply.get("error"))
                self._stop_worker_unlocked()
                self._cfg_key = None
                raise RuntimeError(self._load_error)
            self.last_load_s = float(reply.get("load_s") or 0.0)
            self.last_mlx = reply.get("mlx") if isinstance(reply.get("mlx"), dict) else None
            self._load_error = None
            self._last_used = time.time()
            if cfg.get("keep_warm", True):
                self._arm_idle_timer_unlocked()
            else:
                # One-shot: caller may unload after synthesize
                pass

    def synthesize(self, cfg: dict[str, Any], *, text: str, out: Path) -> dict[str, Any]:
        with self._lock:
            self.ensure(cfg)  # nested lock is RLock
            reply = self._request_unlocked(
                {
                    "op": "synthesize",
                    "text": text,
                    "ref_audio": cfg["ref_audio"],
                    "ref_text": cfg["ref_text"],
                    "out": str(out),
                    "temperature": cfg.get("temperature", 0.3),
                    "repetition_penalty": cfg.get("repetition_penalty", 1.3),
                    "language": "auto",
                },
                timeout=300,
            )
            if not reply.get("ok"):
                raise RuntimeError(str(reply.get("error") or "synthesize_failed"))
            self.last_gen_s = float(reply.get("gen_s") or 0.0)
            self.last_mlx = reply.get("mlx") if isinstance(reply.get("mlx"), dict) else None
            self._last_used = time.time()
            if cfg.get("keep_warm", True):
                self._arm_idle_timer_unlocked()
            else:
                try:
                    self._request_unlocked({"op": "unload"}, timeout=60)
                except Exception:
                    pass
                self._stop_worker_unlocked()
                self._cfg_key = None
            return reply

    def mem(self) -> dict[str, Any]:
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                return {"warm": False}
            try:
                reply = self._request_unlocked({"op": "mem"}, timeout=10)
                return reply
            except Exception as exc:  # noqa: BLE001
                return {"warm": True, "error": str(exc)}


_holder: Qwen3EngineHolder | None = None
_holder_lock = threading.Lock()


def get_qwen3_holder() -> Qwen3EngineHolder:
    global _holder
    with _holder_lock:
        if _holder is None:
            _holder = Qwen3EngineHolder()
        return _holder


def reset_qwen3_for_tests() -> None:
    get_qwen3_holder().reset()


def _vm_swapouts() -> int | None:
    try:
        for line in subprocess.check_output(["vm_stat"], text=True).splitlines():
            if line.startswith("Swapouts:"):
                return int(line.split(":", 1)[1].strip().rstrip("."))
    except Exception:
        return None
    return None


class Qwen3TtsBackend:
    """EN → Qwen3-TTS→afplay; ES → native say. One fallback, no double-play."""

    name = "qwen3_tts"

    def __init__(
        self,
        *,
        cfg: dict[str, Any],
        prompt_config: dict[str, Any] | None = None,
        voice: str | None = None,
        rate: int | None = None,
        voice_es: str | None = None,
    ) -> None:
        self.cfg = cfg
        self.prompt_config = prompt_config
        self.rate = rate
        self.voice = voice
        self.voice_es = voice_es
        self._say_es = LocalTTSBackend(voice=voice_es or voice, rate=rate)
        self._say_en = LocalTTSBackend(voice=voice, rate=rate)
        self._play_lock = threading.RLock()
        self._play_proc: subprocess.Popen[Any] | None = None
        self._holder = get_qwen3_holder()
        self._tmpdir = Path(tempfile.mkdtemp(prefix="vega-qwen3-"))
        self.last_path: str = "none"
        self.last_error: str | None = None
        self.last_gen_s: float | None = None
        self.last_ttfa_s: float | None = None
        self.last_mlx: dict[str, Any] | None = None
        self.last_swapouts_delta: int | None = None

    def available(self) -> bool:
        ref = Path(self.cfg.get("ref_audio") or "")
        py = Path(self.cfg.get("python_path") or "")
        return bool(self.cfg.get("ref_text")) and ref.is_file() and py.is_file()

    def stop(self) -> None:
        self._say_es.stop()
        self._say_en.stop()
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

    def _fallback_en(
        self, text: str, *, cancel_event: threading.Event | None
    ) -> bool:
        """Single fallback: RVC if allowed/available, else say. Never after play.

        When VEGA_TTS_REF_B_STRICT is on (Core Experimental), never switch voice:
        refuse Apple say / RVC and leave display/error to the caller.
        """
        import os

        if cancel_event is not None and cancel_event.is_set():
            return False
        strict = (os.environ.get("VEGA_TTS_REF_B_STRICT") or "").strip().casefold() in {
            "1",
            "true",
            "yes",
            "on",
        }
        if strict:
            self.last_path = "ref_b_failed_no_fallback"
            self.last_error = self.last_error or "ref_b_strict_no_voice_switch"
            return False
        if self.cfg.get("fallback_rvc", True):
            try:
                from context.tts_rvc import DoomRvcBackend, rvc_config

                # Prefer RVC path even if [tts_rvc] disabled — qwen3 owns opt-in.
                # Still require RVC assets to exist.
                rcfg = rvc_config(
                    self.prompt_config
                    if isinstance(self.prompt_config, dict)
                    else {"tts_rvc": {"enabled": True}}
                )
                rcfg = dict(rcfg)
                rcfg["enabled"] = True
                # Ensure we do not keep qwen3+RVC warm together: unload qwen3 first.
                self._holder.reset()
                be = DoomRvcBackend(
                    cfg=rcfg,
                    voice=self.voice,
                    rate=self.rate,
                    voice_es=self.voice_es,
                )
                ok = be.speak(text, cancel_event=cancel_event)
                self.last_path = f"rvc_fallback:{getattr(be, 'last_path', '?')}"
                self.last_error = getattr(be, "last_error", None)
                return ok
            except Exception as exc:  # noqa: BLE001
                self.last_error = f"rvc_fallback_failed:{type(exc).__name__}: {exc}"
        self.last_path = "say_fallback"
        return self._say_en.speak(text, cancel_event=cancel_event)

    def set_speech_phase_callback(self, cb) -> None:  # noqa: ANN001
        self._speech_phase_cb = cb

    def _emit_speech_phase(self, name: str) -> None:
        cb = getattr(self, "_speech_phase_cb", None)
        if cb is None:
            return
        try:
            cb(name)
        except Exception:
            pass


    def _clean_for_en(self, text: str) -> str:
        cleaned = (text or "").strip()
        if not cleaned:
            return ""
        try:
            from context.speech_safe import sanitize_tts_utterance

            cleaned = sanitize_tts_utterance(cleaned)
        except Exception:
            pass
        return (cleaned or "").strip()

    def prepare_utterance(
        self,
        text: str,
        *,
        cancel_event: threading.Event | None = None,
        announce: bool = True,
    ):
        """Synthesize to a temp WAV without playing. Used for playback prefetch."""
        cleaned = self._clean_for_en(text)
        if not cleaned:
            return None
        force_en = True
        try:
            from context.output_policy import assistant_output_language

            force_en = assistant_output_language(self.prompt_config) == "en"
        except Exception:
            force_en = True
        lang = "en" if force_en else detect_speech_language(cleaned)
        if lang != "en" or not self.available():
            return None
        if cancel_event is not None and cancel_event.is_set():
            return None
        out = self._tmpdir / f"qwen3_prep_{int(time.time() * 1000)}.wav"
        if announce:
            self._emit_speech_phase("synthesizing")
        reply = self._holder.synthesize(self.cfg, text=cleaned, out=out)
        self.last_gen_s = float(reply.get("gen_s") or 0.0)
        self.last_mlx = reply.get("mlx") if isinstance(reply.get("mlx"), dict) else None
        try:
            from context.tts_debug import record_tts_chunk

            record_tts_chunk(
                text=cleaned,
                kind="qwen3_prep",
                wav_path=out,
                meta={"gen_s": reply.get("gen_s"), "path": "qwen3_en_prep"},
                prompt_config=self.prompt_config
                if isinstance(self.prompt_config, dict)
                else None,
            )
        except Exception:
            pass
        return out

    def play_utterance(
        self, path, *, cancel_event: threading.Event | None = None
    ) -> bool:
        from pathlib import Path as _Path

        wav = _Path(path)
        if not wav.is_file():
            return False
        if cancel_event is not None and cancel_event.is_set():
            return False
        self._emit_speech_phase("speaking")
        ok = self._play_wav(wav, cancel_event=cancel_event)
        try:
            wav.unlink(missing_ok=True)
        except Exception:
            pass
        # Instrumentation only: prepare+play previously left last_path="none"
        # even after successful Reference B playback.
        if cancel_event is not None and cancel_event.is_set():
            self.last_path = "qwen3_canceled"
            return False
        if ok:
            self.last_path = "qwen3_en"
            self.last_error = None
        else:
            self.last_path = "qwen3_play_error"
        return bool(ok)

    def speak(self, text: str, *, cancel_event: threading.Event | None = None) -> bool:
        cleaned = (text or "").strip()
        if not cleaned:
            return False
        try:
            from context.speech_safe import sanitize_tts_utterance

            cleaned = sanitize_tts_utterance(cleaned)
        except Exception:
            pass
        if not cleaned:
            return False
        force_en = True
        try:
            from context.output_policy import assistant_output_language

            force_en = assistant_output_language(self.prompt_config) == "en"
        except Exception:
            force_en = True
        lang = "en" if force_en else detect_speech_language(cleaned)
        if lang != "en":
            self.last_path = "say_es"
            return self._say_es.speak(cleaned, cancel_event=cancel_event)

        if not self.available():
            self.last_error = "qwen3_unavailable"
            return self._fallback_en(cleaned, cancel_event=cancel_event)

        out = self._tmpdir / f"qwen3_{int(time.time() * 1000)}.wav"
        swap0 = _vm_swapouts()
        t0 = time.perf_counter()
        played = False
        try:
            if cancel_event is not None and cancel_event.is_set():
                return False
            self._emit_speech_phase("synthesizing")
            reply = self._holder.synthesize(self.cfg, text=cleaned, out=out)
            self.last_gen_s = float(reply.get("gen_s") or 0.0)
            self.last_mlx = reply.get("mlx") if isinstance(reply.get("mlx"), dict) else None
            if cancel_event is not None and cancel_event.is_set():
                return False
            # TTFA ≈ synth complete → first afplay sample (full-chunk; sentence streaming
            # is owned by SpeechQueue / speech_safe, not Prosody C).
            try:
                from context.tts_debug import record_tts_chunk

                record_tts_chunk(
                    text=cleaned,
                    kind="qwen3_synth",
                    wav_path=out,
                    meta={
                        "gen_s": reply.get("gen_s"),
                        "path": "qwen3_en",
                    },
                    prompt_config=self.prompt_config
                    if isinstance(self.prompt_config, dict)
                    else None,
                )
            except Exception:
                pass
            self._emit_speech_phase("speaking")
            t_play0 = time.perf_counter()
            ok = self._play_wav(out, cancel_event=cancel_event)
            played = True
            self.last_ttfa_s = round(t_play0 - t0, 3)
            self.last_path = "qwen3_en"
            self.last_error = None
            swap1 = _vm_swapouts()
            if swap0 is not None and swap1 is not None:
                self.last_swapouts_delta = swap1 - swap0
            return ok
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"{type(exc).__name__}: {exc}"
            if played:
                # Never re-speak after audible start.
                self.last_path = "qwen3_play_error"
                return False
            # One Reference B retry before any fallback.
            try:
                if cancel_event is not None and cancel_event.is_set():
                    return False
                self._emit_speech_phase("synthesizing")
                reply = self._holder.synthesize(self.cfg, text=cleaned, out=out)
                self.last_gen_s = float(reply.get("gen_s") or 0.0)
                if cancel_event is not None and cancel_event.is_set():
                    return False
                self._emit_speech_phase("speaking")
                ok = self._play_wav(out, cancel_event=cancel_event)
                self.last_path = "qwen3_en_retry"
                self.last_error = None
                return ok
            except Exception as retry_exc:  # noqa: BLE001
                self.last_error = (
                    f"retry_failed:{type(retry_exc).__name__}: {retry_exc}; "
                    f"first:{type(exc).__name__}: {exc}"
                )
            return self._fallback_en(cleaned, cancel_event=cancel_event)
        finally:
            out.unlink(missing_ok=True)


def make_qwen3_backend(
    *,
    prompt_config: dict[str, Any] | None,
    voice: str | None,
    rate: int | None,
    voice_en: str | None,
    voice_es: str | None,
) -> Qwen3TtsBackend:
    cfg = qwen3_config(prompt_config)
    return Qwen3TtsBackend(
        cfg=cfg,
        prompt_config=prompt_config,
        voice=voice_en or voice,
        rate=rate,
        voice_es=voice_es or voice,
    )


def make_tts_backend(
    *,
    prompt_config: dict[str, Any] | None,
    voice: str | None,
    rate: int | None,
    voice_en: str | None,
    voice_es: str | None,
) -> LocalTTSBackend | Any:
    """Unified factory: Qwen3 > RVC > macOS say. Never enables both MLX paths warm."""
    if qwen3_enabled(prompt_config):
        # Explicitly do not start RVC warm path when Qwen3 is selected.
        return make_qwen3_backend(
            prompt_config=prompt_config,
            voice=voice,
            rate=rate,
            voice_en=voice_en,
            voice_es=voice_es,
        )
    from context.tts_rvc import make_tts_backend as make_rvc_backend

    return make_rvc_backend(
        prompt_config=prompt_config,
        voice=voice,
        rate=rate,
        voice_en=voice_en,
        voice_es=voice_es,
    )
