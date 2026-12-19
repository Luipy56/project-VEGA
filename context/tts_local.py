"""Replaceable local macOS TTS backend (say). Disabled unless explicitly enabled."""

from __future__ import annotations

from concurrent.futures import Future

import os
import shutil
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable


def detect_speech_language(text: str) -> str:
    """Lightweight ES/EN hint. No second LLM."""
    import re

    raw = (text or "").casefold()
    if not raw.strip():
        return "en"
    # Punctuation must not break word markers ("Hola." vs " hola ").
    low = re.sub(r"[^\wáéíóúñü]+", " ", raw, flags=re.UNICODE)
    low = f" {low.strip()} "
    # Spanish markers
    es_hits = 0
    for ch in "áéíóúñü¿¡":
        es_hits += raw.count(ch)
    for w in (
        " qué ", " que ", " cómo ", " como ", " por qué ", " gracias ",
        " hola ", " investiga ", " explica ", " tú ", " usted ",
        " el ", " la ", " los ", " las ", " una ", " unos ",
        " soy ", " sistemas ", " nominales ", " prueba ", " escucha ",
    ):
        if w in low:
            es_hits += 1
    en_hits = 0
    for w in (
        " the ", " what ", " why ", " how ", " please ", " hello ",
        " investigate ", " explain ", " a ", " an ", " is ",
        " systems ", " nominal ", " online ",
    ):
        if w in low:
            en_hits += 1
    if es_hits > en_hits:
        return "es"
    return "en"


def list_installed_voices() -> list[tuple[str, str]]:
    """Return [(voice_name, locale)] from `say -v ?`."""
    if not shutil.which("say"):
        return []
    try:
        out = subprocess.check_output(["say", "-v", "?"], stderr=subprocess.STDOUT, text=True)
    except (OSError, subprocess.CalledProcessError):
        return []
    rows: list[tuple[str, str]] = []
    for line in out.splitlines():
        line = line.strip()
        if not line or "#" not in line:
            continue
        left = line.split("#", 1)[0].rstrip()
        parts = left.rsplit(None, 1)
        if len(parts) != 2:
            continue
        name, loc = parts[0].strip(), parts[1].strip()
        rows.append((name, loc))
    return rows


def resolve_voice(
    *,
    text: str,
    configured: str | None = None,
    voice_en: str | None = None,
    voice_es: str | None = None,
) -> tuple[str | None, str]:
    """Pick a macOS voice. Prefer explicit config, else language defaults if installed."""
    lang = detect_speech_language(text)
    if configured:
        return configured, lang
    installed = {name: loc for name, loc in list_installed_voices()}
    preferred = []
    if lang == "es":
        preferred = [
            voice_es or "",
            "Mónica",
            "Paulina",
            "Eddy (Spanish (Spain))",
            "Flo (Spanish (Spain))",
        ]
    else:
        preferred = [
            voice_en or "",
            "Samantha",
            "Kathy",
            "Flo (English (US))",
            "Daniel",
            "Alex",
        ]
    for name in preferred:
        if name and name in installed:
            return name, lang
    # locale fallback
    want = "es_" if lang == "es" else "en_"
    for name, loc in installed.items():
        if loc.startswith(want):
            return name, lang
    return None, lang



@dataclass
class SpeechItem:
    text: str
    kind: str  # acknowledgement | final | fragment
    conversation_id: str = ""
    epoch: int = 0
    turn_id: str = ""


class LocalTTSBackend:
    """macOS `say` synthesis. Swap later without changing the scheduler."""

    name = "macos_say"

    def __init__(self, *, voice: str | None = None, rate: int | None = None) -> None:
        self.voice = voice
        self.rate = rate
        self._proc: subprocess.Popen[Any] | None = None
        self._lock = threading.RLock()

    def available(self) -> bool:
        return shutil.which("say") is not None

    def speak(self, text: str, *, cancel_event: threading.Event | None = None) -> bool:
        cleaned = (text or "").strip()
        if not cleaned or not self.available():
            return False
        cmd = ["say"]
        if self.voice:
            cmd.extend(["-v", self.voice])
        if self.rate is not None:
            cmd.extend(["-r", str(int(self.rate))])
        cmd.append(cleaned)
        # Stop any prior utterance without nesting Lock (avoid deadlock).
        self.stop()
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            return False
        with self._lock:
            self._proc = proc
        while True:
            if cancel_event is not None and cancel_event.is_set():
                self.stop()
                return False
            rc = proc.poll()
            if rc is not None:
                with self._lock:
                    if self._proc is proc:
                        self._proc = None
                return rc == 0
            time.sleep(0.05)

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


class SpeechQueue:
    """Ordered speech queue with epoch isolation and cancel."""

    def __init__(self, backend: LocalTTSBackend | None = None) -> None:
        self.backend = backend or LocalTTSBackend()
        self._q: deque[SpeechItem] = deque()
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._cancel = threading.Event()
        self._epoch = 0
        self._conversation_id = ""
        self._worker: threading.Thread | None = None
        self._running = False
        self._spoken: list[str] = []
        self._seen: set[str] = set()
        self._first_audio_at: float | None = None
        self._first_say_start_at: float | None = None
        self._speech_done_at: float | None = None
        self._started_at: float | None = None
        self._last_ack: str = ""
        self._speaking = False
        self._phase = "idle"  # idle|queued|synthesizing|speaking
        self._assistant_turn_active = False
        self._speech_turn_complete = False
        self._prefetch: dict[str, Any] | None = None
        self._pending_synth = 0
        # Per-epoch playback drain futures. MQ waits on these instead of polling
        # or guessing durations. Keyed by SpeechQueue epoch.
        self._drain_futures: dict[int, Future[str]] = {}
        self._drain_reasons: dict[int, str] = {}
        self._chunks_enqueued_for_epoch = 0
        self._fragment_diags: list[dict[str, Any]] = []

    def configure_turn(self, *, conversation_id: str, epoch: int) -> None:
        with self._lock:
            prev_epoch = int(self._epoch)
            new_epoch = int(epoch)
            self._conversation_id = conversation_id
            self._epoch = new_epoch
            self._speech_turn_complete = False
            self._chunks_enqueued_for_epoch = 0
            # Scope nonduplicate text to this turn/epoch only (0.0.127 UAT:
            # cross-turn identical finals were rejected → silent_no_audio).
            if new_epoch != prev_epoch:
                self._seen.clear()
            ep = self._epoch
            if ep not in self._drain_futures or self._drain_futures[ep].done():
                self._drain_futures[ep] = Future()

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            self._running = True
            self._cancel.clear()
            self._worker = threading.Thread(target=self._loop, name="vega-tts", daemon=True)
            self._worker.start()

    def enqueue(self, item: SpeechItem) -> bool:
        text = (item.text or "").strip()
        if not text:
            return False
        with self._lock:
            if (
                item.conversation_id
                and self._conversation_id
                and item.conversation_id != self._conversation_id
            ):
                return False
            if item.conversation_id and item.epoch != self._epoch:
                return False
            # Nonduplicate within the current turn/epoch only.
            if text in self._seen:
                try:
                    from listen.logging_util import log_event

                    text_hash = __import__("hashlib").sha256(
                        text.encode("utf-8")
                    ).hexdigest()[:16]
                    log_event(
                        "tts",
                        "tts.enqueue_rejected",
                        level="INFO",
                        reason="duplicate_in_turn",
                        epoch=self._epoch,
                        turn_id=item.turn_id,
                        kind=item.kind,
                        text_len=len(text),
                        text_hash=text_hash,
                    )
                    try:
                        from context.uat_diagnostics import record_uat_diag

                        record_uat_diag(
                            "tts_enqueue_rejected",
                            reason="duplicate_in_turn",
                            epoch=self._epoch,
                            kind=item.kind,
                            text_hash=text_hash,
                            text_len=len(text),
                            backend=getattr(self.backend, "name", None),
                        )
                    except Exception:
                        pass
                except Exception:
                    pass
                return False
            self._seen.add(text)
            if item.kind == "acknowledgement":
                self._last_ack = text
            self._q.append(item)
            self._chunks_enqueued_for_epoch += 1
            if self._started_at is None:
                self._started_at = time.perf_counter()
        with self._lock:
            self._assistant_turn_active = True
            if self._phase == "idle":
                self._phase = "queued"
        # Arm half-duplex gate as soon as speech is queued (before say starts).
        self._gate_activate(item)
        try:
            from listen.logging_util import log_event

            log_event(
                "tts",
                "tts.lifecycle",
                stage="chunk_queued",
                kind=item.kind,
                epoch=item.epoch,
                turn_id=item.turn_id,
                queued=len(self._q),
                pending_synth=self._pending_synth,
                phase=self._phase,
            )
        except Exception:
            pass
        self._wake.set()
        self.start()
        return True

    def _gate_activate(self, item: SpeechItem) -> None:
        try:
            from listen.listening_gate import get_listening_gate

            get_listening_gate().activate(
                reason=f"enqueue:{item.kind}",
                conversation_id=item.conversation_id or self._conversation_id,
                interaction_id=item.turn_id or "",
            )
        except Exception:
            pass

    def _gate_note_activity(self) -> None:
        try:
            from listen.listening_gate import get_listening_gate

            get_listening_gate().note_playback_activity(reason="speak_chunk")
        except Exception:
            pass

    def _gate_note_queue_idle(self, *, reason: str) -> None:
        try:
            from listen.listening_gate import get_listening_gate

            get_listening_gate().note_queue_idle(reason=reason)
        except Exception:
            pass

    def _gate_end_turn(self, *, reason: str) -> None:
        try:
            from listen.listening_gate import get_listening_gate

            get_listening_gate().end_turn(reason=reason)
        except Exception:
            pass

    def _gate_force_release(self, *, reason: str) -> None:
        try:
            from listen.listening_gate import get_listening_gate

            get_listening_gate().force_release(reason=reason)
        except Exception:
            pass

    def drop_pending_acknowledgements(self, *, reason: str = "stale_ack") -> int:
        """Remove unplayed acknowledgement items so finals are not delayed.

        Does not interrupt an acknowledgement that is already synthesizing or
        speaking (avoids overlapping audio mid-utterance).
        """
        dropped = 0
        with self._lock:
            if not self._q:
                return 0
            kept: deque[SpeechItem] = deque()
            for item in self._q:
                if item.kind == "acknowledgement":
                    dropped += 1
                    try:
                        self._seen.discard(item.text)
                    except Exception:
                        pass
                    continue
                kept.append(item)
            self._q = kept
            if dropped and self._last_ack:
                # Allow the same ack text later this process if a new turn needs it.
                pass
        if dropped:
            try:
                from listen.logging_util import log_event

                log_event(
                    "tts",
                    "tts.ack_discarded",
                    level="INFO",
                    reason=reason,
                    dropped=dropped,
                    phase=self._phase,
                )
            except Exception:
                pass
            self._wake.set()
        return dropped


    def _signal_drain_unlocked(self, epoch: int, reason: str) -> None:
        """Resolve the drain Future for epoch (idempotent). Caller holds lock optional."""
        fut = self._drain_futures.get(int(epoch))
        self._drain_reasons[int(epoch)] = reason
        if fut is not None and not fut.done():
            fut.set_result(reason)

    def signal_drain(self, *, epoch: int | None = None, reason: str = "complete") -> None:
        with self._lock:
            ep = self._epoch if epoch is None else int(epoch)
            self._signal_drain_unlocked(ep, reason)
            backend_name = getattr(self.backend, "name", None)
            chunks = int(self._chunks_enqueued_for_epoch)
        try:
            from context.uat_diagnostics import record_uat_diag

            record_uat_diag(
                "tts_drain",
                epoch=ep,
                reason=reason,
                backend=backend_name,
                chunks_enqueued=chunks,
            )
        except Exception:
            pass

    def take_fragment_diags(self, *, epoch: int | None = None) -> list[dict[str, Any]]:
        """Return and clear per-fragment TTS diagnostics for one epoch."""
        with self._lock:
            rows = list(getattr(self, "_fragment_diags", []) or [])
            if epoch is None:
                self._fragment_diags = []
                return rows
            keep = [r for r in rows if r.get("epoch") != epoch]
            taken = [r for r in rows if r.get("epoch") == epoch]
            self._fragment_diags = keep
            return taken

    def wait_turn_drain(
        self,
        *,
        epoch: int,
        cancel_event: threading.Event | None = None,
        timeout: float = 180.0,
    ) -> str:
        """Block until playback for epoch drains, or cancel/timeout.

        This is the authoritative MQ synchronization point. Do not substitute
        sleeps or speech_turn_complete alone.
        """
        ep = int(epoch)
        with self._lock:
            fut = self._drain_futures.get(ep)
            if fut is None:
                prior = self._drain_reasons.get(ep)
                if prior:
                    # Silent/complete was signaled before a waiter created the Future.
                    return str(prior)
                # 0.0.131: Rejected / no-audio turns must not create an orphan
                # Future that never resolves (MQ hang / UnexpectedModelBehavior).
                return "silent_no_audio"
            # Same epoch, zero chunks, already marked complete -> release immediately.
            if (
                ep == int(self._epoch)
                and int(self._chunks_enqueued_for_epoch) == 0
                and bool(self._speech_turn_complete)
                and not fut.done()
            ):
                self._signal_drain_unlocked(ep, "silent_no_audio")
        deadline = time.time() + float(timeout)
        while time.time() < deadline:
            if cancel_event is not None and cancel_event.is_set():
                with self._lock:
                    self._signal_drain_unlocked(ep, "canceled")
                return "canceled"
            if fut.done():
                try:
                    return str(fut.result(timeout=0))
                except Exception:
                    return "complete"
            # Short wait on future without busy-spin; still honor cancel.
            try:
                return str(fut.result(timeout=0.05))
            except Exception:
                continue
        return "timeout"

    def mark_speech_turn_complete(self, *, reason: str = "scheduler_complete") -> None:
        """Scheduler finished enqueueing; end gate only after playback + synth drain.

        When any chunk was accepted for this epoch, *never* resolve the drain
        Future here. The worker resolves after synthesis + playback. Resolving
        on empty-queue alone races with pop→speak (UAT phase1-20261216-185620).
        """
        with self._lock:
            self._speech_turn_complete = True
            ep = self._epoch
            chunks = int(self._chunks_enqueued_for_epoch)
            busy = (
                bool(self._q)
                or bool(self._speaking)
                or int(self._pending_synth) > 0
                or str(self._phase or "") in {"queued", "synthesizing", "speaking"}
            )
            truly_silent = chunks == 0 and not busy and not self._cancel.is_set()
        if truly_silent:
            self._gate_end_turn(reason=reason)
            self.signal_drain(epoch=ep, reason="silent_no_audio")
            return
        # Chunks exist (or worker already holding one): wait for worker drain.
        self._wake.set()

    def cancel(self, *, release_gate: bool = True) -> None:
        """Drop queued/in-flight speech and bump epoch.

        release_gate=False keeps ListeningGate open for internal reconcile
        (cancel then immediately re-enqueue). User/UI cancel should leave True.
        """
        with self._lock:
            prior_epoch = self._epoch
            self._q.clear()
            self._seen.clear()
            self._speech_turn_complete = True
            self._signal_drain_unlocked(prior_epoch, "canceled")
            self._epoch += 1  # invalidate in-flight / late chunks for prior turn
            self._cancel.set()
            self._wake.set()
            self._phase = "idle"
            self._assistant_turn_active = False
            self._speaking = False
            self._pending_synth = 0
            self._prefetch = None
        self.backend.stop()
        # Stop current audio, then allow new enqueues without a sticky cancel latch.
        time.sleep(0.05)
        with self._lock:
            self._cancel.clear()
            self._speaking = False
        if release_gate:
            self._gate_force_release(reason="tts_cancel")

    def reset(self, *, reason: str = "reset") -> None:
        self.cancel()
        with self._lock:
            self._spoken.clear()
            self._seen.clear()
            self._first_audio_at = None
            self._first_say_start_at = None
            self._speech_done_at = None
            self._started_at = None
            self._last_ack = ""
            self._cancel.clear()
            self._speaking = False
            self._speech_turn_complete = False
            self._phase = "idle"
            self._assistant_turn_active = False
            self._prefetch = None
        self._gate_force_release(reason=f"tts_reset:{reason}")

    def new_conversation(self, *, conversation_id: str, epoch: int) -> None:
        self.reset(reason="new_conversation")
        self.configure_turn(conversation_id=conversation_id, epoch=epoch)
        self._gate_force_release(reason="new_conversation")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            def _ms(mark: float | None) -> float | None:
                if mark is None or self._started_at is None:
                    return None
                return round((mark - self._started_at) * 1000.0, 1)

            queued = len(self._q)
            speaking = bool(self._speaking)
            phase = str(self._phase or "idle")
            turn_active = bool(self._assistant_turn_active)
            pending_synth = int(self._pending_synth)
            active = speaking or queued > 0 or turn_active or pending_synth > 0
            return {
                "queued": queued,
                "speaking": speaking,
                "phase": phase,
                "pending_synth": pending_synth,
                "synthesizing": phase == "synthesizing" or pending_synth > 0,
                "assistant_turn_active": turn_active,
                # True while synthesis/playback or ordered chunks remain.
                "active": active,
                "speech_turn_complete": bool(self._speech_turn_complete),
                "spoken_count": len(self._spoken),
                "spoken_text": " ".join(self._spoken),
                "first_audio_ms": _ms(self._first_audio_at),
                "first_say_start_ms": _ms(self._first_say_start_at),
                "speech_completed_ms": _ms(self._speech_done_at),
                "epoch": self._epoch,
                "conversation_id": self._conversation_id,
                "backend": self.backend.name,
                "available": self.backend.available(),
                "voice": getattr(self.backend, "voice", None),
            }

    def _loop(self) -> None:
        while True:
            self._wake.wait(timeout=0.5)
            self._wake.clear()
            while True:
                with self._lock:
                    if self._cancel.is_set():
                        self._q.clear()
                        self._cancel.clear()
                        break
                    if not self._q:
                        break
                    item = self._q.popleft()
                    # Claim the chunk before releasing the lock so
                    # mark_speech_turn_complete cannot see "idle + empty".
                    self._speaking = True
                    self._phase = "synthesizing"
                    epoch = self._epoch
                    cid = self._conversation_id
                if item.conversation_id and cid and item.conversation_id != cid:
                    with self._lock:
                        self._speaking = False
                        self._phase = "queued" if self._q else "idle"
                    continue
                if item.conversation_id and item.epoch != epoch:
                    with self._lock:
                        self._speaking = False
                        self._phase = "queued" if self._q else "idle"
                    continue
                now = time.perf_counter()
                if self._first_say_start_at is None:
                    self._first_say_start_at = now
                if self._first_audio_at is None:
                    # Best-effort: process start is the earliest measurable audio proxy.
                    self._first_audio_at = now
                # Re-assert gate immediately before audio (covers adjacent fragments).
                self._gate_activate(item)
                self._gate_note_activity()
                ok = False
                speak_error = False
                # _speaking / synthesizing already claimed at pop.
                with self._lock:
                    self._speaking = True
                    self._phase = "synthesizing"
                t_item0 = time.perf_counter()
                synth_s = 0.0
                play_s = 0.0
                gap_before_s = 0.0
                try:
                    # Backends that distinguish synth vs play may flip phase.
                    if hasattr(self.backend, "set_speech_phase_callback"):
                        def _phase_cb(name: str, _q=self) -> None:
                            with _q._lock:
                                if name not in {"synthesizing", "speaking", "idle"}:
                                    return
                                # Never let prefetch synthesis override audible playback.
                                if name == "synthesizing" and _q._phase == "speaking":
                                    return
                                _q._phase = name
                        try:
                            self.backend.set_speech_phase_callback(_phase_cb)
                        except Exception:
                            pass
                    # Prefer prepare+play when available so the next chunk can
                    # synthesize while the current WAV plays (single model lock).
                    prepared = None
                    prefetch = getattr(self, "_prefetch", None)
                    if (
                        isinstance(prefetch, dict)
                        and prefetch.get("text") == item.text
                        and prefetch.get("path")
                    ):
                        prepared = prefetch.get("path")
                        self._prefetch = None
                    if prepared is None and hasattr(self.backend, "prepare_utterance"):
                        t_s0 = time.perf_counter()
                        with self._lock:
                            self._pending_synth += 1
                        try:
                            try:
                                from listen.logging_util import log_event

                                log_event(
                                    "tts",
                                    "tts.lifecycle",
                                    stage="synthesis_started",
                                    epoch=item.epoch,
                                    turn_id=item.turn_id,
                                    pending_synth=self._pending_synth,
                                    queued=len(self._q),
                                )
                            except Exception:
                                pass
                            prepared = self.backend.prepare_utterance(
                                item.text, cancel_event=self._cancel
                            )
                        finally:
                            with self._lock:
                                self._pending_synth = max(0, self._pending_synth - 1)
                            try:
                                from listen.logging_util import log_event

                                log_event(
                                    "tts",
                                    "tts.lifecycle",
                                    stage="synthesis_finished",
                                    epoch=item.epoch,
                                    turn_id=item.turn_id,
                                    pending_synth=self._pending_synth,
                                    queued=len(self._q),
                                )
                            except Exception:
                                pass
                        synth_s = time.perf_counter() - t_s0
                    frag_gen_s = getattr(self.backend, "last_gen_s", None)
                    # Stale epoch: cancel bumped while this chunk was synthesizing.
                    with self._lock:
                        live_epoch = self._epoch
                        cancelled_now = self._cancel.is_set()
                    if item.epoch != live_epoch or cancelled_now:
                        try:
                            from listen.logging_util import log_event

                            log_event(
                                "tts",
                                "tts.stale_epoch_dropped",
                                level="WARNING",
                                item_epoch=item.epoch,
                                live_epoch=live_epoch,
                                kind=item.kind,
                                text_len=len(item.text or ""),
                                had_prepared=prepared is not None,
                            )
                        except Exception:
                            pass
                        if prepared is not None:
                            try:
                                from pathlib import Path as _P

                                _P(str(prepared)).unlink(missing_ok=True)
                            except Exception:
                                pass
                        with self._lock:
                            self._speaking = False
                            self._phase = "queued" if self._q else "idle"
                        continue
                    if prepared is not None and hasattr(self.backend, "play_utterance"):
                        # Kick off next synth while playing, when safe.
                        nxt = None
                        with self._lock:
                            if self._q and not self._cancel.is_set():
                                nxt = self._q[0]
                        if (
                            nxt is not None
                            and hasattr(self.backend, "prepare_utterance")
                            and not self._cancel.is_set()
                        ):
                            def _prefetch_next(text: str = nxt.text, _q=self) -> None:
                                with _q._lock:
                                    _q._pending_synth += 1
                                try:
                                    try:
                                        from listen.logging_util import log_event

                                        log_event(
                                            "tts",
                                            "tts.lifecycle",
                                            stage="synthesis_started",
                                            epoch=_q._epoch,
                                            pending_synth=_q._pending_synth,
                                            queued=len(_q._q),
                                            prefetch=True,
                                        )
                                    except Exception:
                                        pass
                                    path = _q.backend.prepare_utterance(
                                        text,
                                        cancel_event=_q._cancel,
                                        announce=False,
                                    )
                                    if path and not _q._cancel.is_set():
                                        _q._prefetch = {"text": text, "path": path}
                                except Exception:
                                    pass
                                finally:
                                    with _q._lock:
                                        _q._pending_synth = max(0, _q._pending_synth - 1)
                                    try:
                                        from listen.logging_util import log_event

                                        log_event(
                                            "tts",
                                            "tts.lifecycle",
                                            stage="synthesis_finished",
                                            epoch=_q._epoch,
                                            pending_synth=_q._pending_synth,
                                            queued=len(_q._q),
                                            prefetch=True,
                                        )
                                    except Exception:
                                        pass

                            threading.Thread(
                                target=_prefetch_next,
                                name="vega-tts-prefetch",
                                daemon=True,
                            ).start()
                        with self._lock:
                            self._phase = "speaking"
                        t_p0 = time.perf_counter()
                        ok = bool(
                            self.backend.play_utterance(
                                prepared, cancel_event=self._cancel
                            )
                        )
                        play_s = time.perf_counter() - t_p0
                    else:
                        ok = self.backend.speak(item.text, cancel_event=self._cancel)
                        synth_s = time.perf_counter() - t_item0
                    try:
                        from listen.logging_util import log_event

                        log_event(
                            "tts",
                            "tts.chunk_timeline",
                            kind=item.kind,
                            text_len=len(item.text or ""),
                            synth_s=round(synth_s, 3),
                            play_s=round(play_s, 3),
                            total_s=round(time.perf_counter() - t_item0, 3),
                            epoch=item.epoch,
                            turn_id=item.turn_id,
                            prefetched=bool(prepared is not None and prefetch),
                        )
                    except Exception:
                        pass
                    try:
                        path = str(getattr(self.backend, "last_path", "") or "")
                        if not path or path == "none":
                            path = str(getattr(self.backend, "name", "") or "unknown")
                        ref = None
                        cfg = getattr(self.backend, "cfg", None)
                        if isinstance(cfg, dict):
                            ref = cfg.get("ref_audio")
                        frag = {
                            "index": len(self._fragment_diags),
                            "text": item.text,
                            "chars": len(item.text or ""),
                            "kind": item.kind,
                            "backend": path,
                            "backend_name": getattr(self.backend, "name", None),
                            "reference": ref,
                            "synth_s": round(float(synth_s), 3),
                            "play_s": round(float(play_s), 3),
                            "gen_s": frag_gen_s,
                            "prefetched": bool(prepared is not None and prefetch),
                            "retry": "retry" in path,
                            "fallback": ("fallback" in path) or path.startswith("say"),
                            "canceled": bool(self._cancel.is_set()),
                            "ok": bool(ok),
                            "error": getattr(self.backend, "last_error", None),
                            "epoch": item.epoch,
                            "turn_id": item.turn_id,
                        }
                        with self._lock:
                            self._fragment_diags.append(frag)
                    except Exception:
                        pass
                    del gap_before_s  # reserved for future inter-chunk idle measure
                except Exception:
                    speak_error = True
                    # Never leave Always Listening gated after a TTS crash.
                    self._gate_force_release(reason="tts_speak_exception")
                with self._lock:
                    self._speaking = False
                    self._phase = "queued" if self._q else "idle"
                    if ok:
                        self._spoken.append(item.text)
                    self._speech_done_at = time.perf_counter()
                    more = bool(self._q) and not self._cancel.is_set()
                    pending = int(self._pending_synth)
                    turn_done = (
                        bool(self._speech_turn_complete)
                        and not more
                        and pending == 0
                    )
                if self._cancel.is_set():
                    self._gate_force_release(reason="tts_cancelled_mid_speak")
                    break
                if speak_error:
                    # Drain remaining items for this turn; listening already restored.
                    with self._lock:
                        self._q.clear()
                        self._speech_turn_complete = False
                    break
                if more:
                    self._gate_note_activity()
                elif turn_done:
                    # Full assistant turn finished playing — close gate once.
                    with self._lock:
                        self._speech_turn_complete = False
                        self._assistant_turn_active = False
                        self._phase = "idle"
                        self._prefetch = None
                        pending = int(self._pending_synth)
                    try:
                        from listen.logging_util import log_event

                        log_event(
                            "tts",
                            "tts.lifecycle",
                            stage="queue_drained",
                            epoch=epoch,
                            turn_id=item.turn_id,
                            pending_synth=pending,
                            queued=0,
                        )
                        log_event(
                            "tts",
                            "tts.lifecycle",
                            stage="turn_finished",
                            epoch=epoch,
                            turn_id=item.turn_id,
                            pending_synth=pending,
                        )
                    except Exception:
                        pass
                    self.signal_drain(epoch=epoch, reason="complete")
                    self._gate_end_turn(reason="ok" if ok else "speak_failed")
                else:
                    # Queue idle between incremental fragments: keep gate open.
                    self._gate_note_queue_idle(
                        reason="ok" if ok else "speak_failed"
                    )
            # Playback can finish before the scheduler marks the turn complete.
            # On the next wake, close the gate if the queue is already idle.
            idle_epoch = None
            with self._lock:
                if (
                    self._speech_turn_complete
                    and self._assistant_turn_active
                    and not self._q
                    and not self._speaking
                    and int(self._pending_synth) == 0
                    and not self._cancel.is_set()
                ):
                    self._speech_turn_complete = False
                    self._assistant_turn_active = False
                    self._phase = "idle"
                    idle_epoch = self._epoch
            if idle_epoch is not None:
                self.signal_drain(epoch=idle_epoch, reason="complete")
                self._gate_end_turn(reason="idle_turn_complete")


_queue: SpeechQueue | None = None
_queue_lock = threading.Lock()


def get_speech_queue() -> SpeechQueue:
    global _queue
    with _queue_lock:
        if _queue is None:
            _queue = SpeechQueue()
        return _queue


def tts_enabled(prompt_config: dict[str, Any] | None = None) -> bool:
    env = (os.environ.get("VEGA_TTS") or "").strip().casefold()
    if env in {"1", "true", "yes", "on"}:
        return True
    if env in {"0", "false", "no", "off"}:
        return False
    if isinstance(prompt_config, dict):
        block = prompt_config.get("tts")
        if isinstance(block, dict) and "enabled" in block:
            return bool(block.get("enabled"))
    return False


def reset_tts(*, reason: str = "reset") -> None:
    get_speech_queue().reset(reason=reason)
    try:
        from listen.listening_gate import get_listening_gate

        get_listening_gate().force_release(reason=f"reset_tts:{reason}")
    except Exception:
        pass
