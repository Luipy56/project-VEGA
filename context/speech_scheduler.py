"""Adaptive voice scheduler: fast / slow ack / long incremental fragments."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from context.response_events import cheap_acknowledgement
from context.speech_safe import SpeechSafeState, strip_for_speech
from context.tts_local import SpeechItem, SpeechQueue, get_speech_queue, tts_enabled


@dataclass
class TTSConfig:
    enabled: bool = False
    grace_ms: float = 900.0
    voice: str | None = None
    rate: int | None = None

    @classmethod
    def from_prompt_config(cls, prompt_config: dict[str, Any] | None) -> "TTSConfig":
        block = {}
        if isinstance(prompt_config, dict) and isinstance(prompt_config.get("tts"), dict):
            block = prompt_config["tts"]
        return cls(
            enabled=tts_enabled(prompt_config),
            grace_ms=float(block.get("grace_ms", 900.0) or 900.0),
            voice=(str(block["voice"]) if block.get("voice") else None),
            rate=(int(block["rate"]) if block.get("rate") is not None else None),
        )


class SpeechScheduler:
    """Owns speech decisions for one turn. Never uses a second LLM for acks."""

    def __init__(
        self,
        *,
        user_text: str,
        conversation_id: str,
        turn_id: str,
        epoch: int,
        cfg: TTSConfig,
        queue: SpeechQueue | None = None,
        safe: SpeechSafeState | None = None,
    ) -> None:
        self.user_text = user_text
        self.conversation_id = conversation_id
        self.turn_id = turn_id
        self.epoch = epoch
        self.cfg = cfg
        self.queue = queue or get_speech_queue()
        self.safe = safe or SpeechSafeState()
        self._started = time.perf_counter()
        self._ack_spoken = False
        self._ack_timer: threading.Timer | None = None
        self._lock = threading.Lock()
        self._completed = False
        self._cancelled = False
        self._tool_seen = False
        self.ack_ms: float | None = None
        self.first_safe_text_ms: float | None = None
        self.first_audio_ms: float | None = None

        if cfg.enabled:
            if cfg.voice or cfg.rate is not None:
                from context.tts_local import LocalTTSBackend

                self.queue.backend = LocalTTSBackend(voice=cfg.voice, rate=cfg.rate)
            self.queue.configure_turn(conversation_id=conversation_id, epoch=epoch)
            self.queue.start()
            self._ack_timer = threading.Timer(
                max(0.05, cfg.grace_ms / 1000.0), self._maybe_speak_ack
            )
            self._ack_timer.daemon = True
            self._ack_timer.start()

    def _elapsed_ms(self) -> float:
        return (time.perf_counter() - self._started) * 1000.0

    def _enqueue(self, text: str, kind: str) -> None:
        if not self.cfg.enabled or self._cancelled:
            return
        spoken = strip_for_speech(text)
        if not spoken:
            return
        ok = self.queue.enqueue(
            SpeechItem(
                text=spoken,
                kind=kind,
                conversation_id=self.conversation_id,
                epoch=self.epoch,
                turn_id=self.turn_id,
            )
        )
        if ok and self.first_audio_ms is None:
            # Approximate enqueue-as-intent; queue snapshot later has true first_audio.
            self.first_audio_ms = self._elapsed_ms()

    def _maybe_speak_ack(self) -> None:
        with self._lock:
            if self._completed or self._cancelled or self._ack_spoken:
                return
            # Fast path: final answer already ready → skip filler ack speech.
            if self.safe.final_answer_text.strip():
                return
            self._ack_spoken = True
        ack = cheap_acknowledgement(self.user_text)
        # Tool activity: keep ack tied to verified cheap line only.
        self.ack_ms = self._elapsed_ms()
        self._enqueue(ack, "acknowledgement")

    def on_tool_started(self, tool: str = "") -> None:
        del tool
        self._tool_seen = True
        self.safe.on_tool_boundary()

    def on_tool_completed(self, *, request_id: str = "", state: str = "") -> None:
        # Verified tool event only — optional short status, never fabricated findings.
        del request_id
        if not self.cfg.enabled or self._cancelled:
            return
        # Do not speak tool payloads; a slow-ack already covers wait. Optional state line:
        if state and state.casefold() in {"running", "accepted"} and not self._ack_spoken:
            with self._lock:
                self._ack_spoken = True
                self.ack_ms = self._elapsed_ms()
            self._enqueue("Request accepted.", "acknowledgement")

    def on_final_marker(self) -> None:
        flushed = self.safe.on_final_result_marker()
        if flushed and self.first_safe_text_ms is None:
            self.first_safe_text_ms = self._elapsed_ms()
        for sentence in self.safe.pop_speech_sentences():
            self._enqueue(sentence, "fragment")

    def on_text_chunk(self, chunk: str, *, authorized_final: bool) -> None:
        emitted = self.safe.on_text_chunk(chunk, authorized_final=authorized_final)
        if emitted and self.first_safe_text_ms is None:
            self.first_safe_text_ms = self._elapsed_ms()
        if not authorized_final:
            return
        for sentence in self.safe.pop_speech_sentences():
            self._enqueue(sentence, "fragment")

    def complete(self, *, model_output: str = "") -> None:
        with self._lock:
            self._completed = True
        if self._ack_timer is not None:
            self._ack_timer.cancel()
            self._ack_timer = None
        self.safe.reconcile_final(model_output)
        # Fast responses: speak remaining final text once if nothing spoken yet.
        remaining = self.safe.flush_remaining_speech()
        if remaining:
            for part in remaining:
                self._enqueue(part, "final")
        elif model_output and not self.safe.spoken_chunks and self.cfg.enabled:
            # Entire answer finished inside grace with no sentence split yet.
            self._enqueue(model_output, "final")
        snap = self.queue.snapshot()
        if snap.get("first_audio_ms") is not None:
            self.first_audio_ms = snap["first_audio_ms"]

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
        if self._ack_timer is not None:
            self._ack_timer.cancel()
            self._ack_timer = None
        self.queue.cancel()

    def metrics(self) -> dict[str, Any]:
        snap = self.queue.snapshot()
        return {
            "tts_enabled": self.cfg.enabled,
            "ack_ms": None if self.ack_ms is None else round(self.ack_ms, 1),
            "first_safe_text_ms": (
                None
                if self.first_safe_text_ms is None
                else round(self.first_safe_text_ms, 1)
            ),
            "first_audio_ms": snap.get("first_audio_ms"),
            "spoken_text": snap.get("spoken_text") or self.safe.spoken_text,
            "display_len": len(self.safe.display_text),
            "final_len": len(self.safe.final_answer_text),
            "provisional_len": len(self.safe.provisional_text),
            "ack_spoken": self._ack_spoken,
            "tool_seen": self._tool_seen,
        }
