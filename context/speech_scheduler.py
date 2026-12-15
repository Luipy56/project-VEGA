"""Adaptive voice scheduler: fast / slow ack / long incremental fragments."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from context.response_events import (
    TOOL_PROGRESS_ACK,
    cheap_acknowledgement,
    should_speak_acknowledgement,
)
from context.speech_safe import SpeechSafeState, sanitize_tts_utterance, strip_for_speech
from context.tts_local import SpeechItem, SpeechQueue, get_speech_queue, tts_enabled


@dataclass
class TTSConfig:
    enabled: bool = False
    grace_ms: float = 900.0
    voice: str | None = None
    voice_en: str | None = None
    voice_es: str | None = None
    rate: int | None = None
    max_spoken_sentences: int = 12
    max_spoken_chars: int = 1600
    self_listening_protection: bool = True
    listening_resume_delay_ms: int = 400
    min_tool_ack_ms: float = 600.0
    tool_progress_ack: bool = True
    rvc_enabled: bool = False
    prompt_config: dict[str, Any] | None = None

    @classmethod
    def from_prompt_config(cls, prompt_config: dict[str, Any] | None) -> "TTSConfig":
        from context.tts_rvc import rvc_enabled as _rvc_enabled

        block = {}
        if isinstance(prompt_config, dict) and isinstance(prompt_config.get("tts"), dict):
            block = prompt_config["tts"]
        delay_raw = block.get("listening_resume_delay_ms", 400)
        try:
            delay_ms = int(delay_raw)
        except (TypeError, ValueError):
            delay_ms = 400
        return cls(
            enabled=tts_enabled(prompt_config),
            grace_ms=float(block.get("grace_ms", 900.0) or 900.0),
            voice=(str(block["voice"]) if block.get("voice") else None),
            voice_en=(str(block["voice_en"]) if block.get("voice_en") else None),
            voice_es=(str(block["voice_es"]) if block.get("voice_es") else None),
            rate=(int(block["rate"]) if block.get("rate") is not None else None),
            max_spoken_sentences=int(block.get("max_spoken_sentences", 12) or 12),
            max_spoken_chars=int(block.get("max_spoken_chars", 1600) or 1600),
            self_listening_protection=bool(
                block.get("self_listening_protection", True)
            ),
            listening_resume_delay_ms=max(0, min(5000, delay_ms)),
            min_tool_ack_ms=float(block.get("min_tool_ack_ms", 600.0) or 600.0),
            tool_progress_ack=bool(block.get("tool_progress_ack", True)),
            rvc_enabled=_rvc_enabled(prompt_config),
            prompt_config=prompt_config if isinstance(prompt_config, dict) else None,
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
        self._tool_started_at: float | None = None
        self._tool_ack_timer: threading.Timer | None = None
        self.ack_ms: float | None = None
        self.first_safe_text_ms: float | None = None
        self.first_audio_ms: float | None = None

        self._spoken_sentence_count = 0
        self._spoken_char_count = 0
        self._voice_lang = "en"
        if cfg.enabled:
            from context.tts_local import resolve_voice
            from context.tts_qwen3 import make_tts_backend
            from listen.listening_gate import configure_listening_gate_from_tts_config

            configure_listening_gate_from_tts_config(
                {
                    "tts": {
                        "self_listening_protection": cfg.self_listening_protection,
                        "listening_resume_delay_ms": cfg.listening_resume_delay_ms,
                    }
                }
            )
            # Assistant replies are English-first; do not pick ES say from user STT language.
            voice, lang = resolve_voice(
                text=user_text,
                configured=cfg.voice,
                voice_en=cfg.voice_en,
                voice_es=cfg.voice_es,
            )
            policy_lang = "en"
            try:
                from context.output_policy import assistant_output_language

                policy_lang = assistant_output_language(cfg.prompt_config)
            except Exception:
                policy_lang = "en"
            if policy_lang == "en":
                lang = "en"
                if cfg.voice_en:
                    voice = cfg.voice_en
            self._voice_lang = lang
            # Qwen3 > RVC > say; ES stays native say. Backends load only when enabled.
            self.queue.backend = make_tts_backend(
                prompt_config=cfg.prompt_config,
                voice=voice,
                rate=cfg.rate,
                voice_en=cfg.voice_en,
                voice_es=cfg.voice_es,
            )
            self.queue.configure_turn(conversation_id=conversation_id, epoch=epoch)
            self.queue.start()
            self._ack_timer = threading.Timer(
                max(0.05, cfg.grace_ms / 1000.0), self._maybe_speak_ack
            )
            self._ack_timer.daemon = True
            self._ack_timer.start()

    def _elapsed_ms(self) -> float:
        return (time.perf_counter() - self._started) * 1000.0


    def _allow_long_form(self) -> bool:
        """User explicitly asked for detail — do not silently hit the speech wall."""
        low = (self.user_text or "").casefold()
        cues = (
            "explain further",
            "tell me more",
            "in detail",
            "detailed",
            "long answer",
            "more detail",
            "go deeper",
            "elaborate",
            "explicame mas",
            "explícame más",
            "con detalle",
            "mas detalle",
            "más detalle",
        )
        return any(c in low for c in cues)

    def _enqueue(self, text: str, kind: str, *, force: bool = False) -> None:
        if not self.cfg.enabled or self._cancelled:
            return
        raw = text or ""
        if kind != "acknowledgement":
            from context.speech_safe import strip_role_instruction_echo

            raw = strip_role_instruction_echo(raw, user_text=self.user_text)
        spoken = (
            sanitize_tts_utterance(raw)
            if kind != "acknowledgement"
            else strip_for_speech(raw)
        )
        if kind == "acknowledgement":
            spoken = sanitize_tts_utterance(spoken)
        if not spoken:
            return
        try:
            from context.tts_debug import record_tts_chunk

            record_tts_chunk(
                text=spoken,
                kind=kind,
                conversation_id=self.conversation_id,
                turn_id=self.turn_id,
                meta={
                    "source": "speech_scheduler",
                    "visible_text": (self.safe.display_text or "")[:2000],
                    "final_answer_text": (self.safe.final_answer_text or "")[:2000],
                    "user_text": (self.user_text or "")[:500],
                    "force": bool(force),
                },
                prompt_config=self.cfg.prompt_config,
            )
        except Exception:
            pass
        # Do not re-speak the acknowledgement as part of the answer.
        last_ack = getattr(self.queue, "_last_ack", "") or ""
        if kind != "acknowledgement" and last_ack and spoken == last_ack:
            return
        # Soft streaming budget - never silently drop final/forced remainder.
        if (
            kind != "acknowledgement"
            and not force
            and kind != "final"
            and not self._allow_long_form()
        ):
            if self._spoken_sentence_count >= self.cfg.max_spoken_sentences:
                try:
                    from listen.logging_util import log_event

                    log_event(
                        "tts",
                        "tts.speech_budget_hit",
                        level="WARNING",
                        reason="max_spoken_sentences",
                        limit=self.cfg.max_spoken_sentences,
                        spoken_sentence_count=self._spoken_sentence_count,
                        preview=spoken[:160],
                    )
                except Exception:
                    pass
                return
            if self._spoken_char_count >= self.cfg.max_spoken_chars:
                try:
                    from listen.logging_util import log_event

                    log_event(
                        "tts",
                        "tts.speech_budget_hit",
                        level="WARNING",
                        reason="max_spoken_chars",
                        limit=self.cfg.max_spoken_chars,
                        spoken_char_count=self._spoken_char_count,
                        preview=spoken[:160],
                    )
                except Exception:
                    pass
                return
        if kind != "acknowledgement":
            try:
                self.queue.drop_pending_acknowledgements(reason=f"superseded_by_{kind}")
            except Exception:
                pass
        ok = self.queue.enqueue(
            SpeechItem(
                text=spoken,
                kind=kind,
                conversation_id=self.conversation_id,
                epoch=self.epoch,
                turn_id=self.turn_id,
            )
        )
        if ok and kind != "acknowledgement":
            self._spoken_sentence_count += 1
            self._spoken_char_count += len(spoken)
        if ok and self.first_audio_ms is None:
            # Enqueue intent; queue snapshot has say-process start.
            self.first_audio_ms = self._elapsed_ms()

    def _cancel_tool_ack_timer(self) -> None:
        t = getattr(self, "_tool_ack_timer", None)
        self._tool_ack_timer = None
        if t is not None:
            try:
                t.cancel()
            except Exception:
                pass

    def _maybe_speak_ack(self) -> None:
        """Grace-timer ack: only after a tool has actually started (0.0.113)."""
        with self._lock:
            if self._completed or self._cancelled or self._ack_spoken:
                return
            if self.safe.final_answer_text.strip():
                return
            # Do not announce work before a verified tool start.
            if not self._tool_seen:
                return
            if not should_speak_acknowledgement(self.user_text, tool_seen=True):
                return
            self._ack_spoken = True
        ack = cheap_acknowledgement(self.user_text, tool_seen=True)
        if not ack:
            return
        self.ack_ms = self._elapsed_ms()
        self._enqueue(ack, "acknowledgement")

    def _speak_tool_progress_ack(self) -> None:
        """Fire generic tool ack after min_tool_ack_ms if still useful."""
        with self._lock:
            self._tool_ack_timer = None
            if (
                self._completed
                or self._cancelled
                or self._ack_spoken
                or not self.cfg.tool_progress_ack
            ):
                return
            if self.safe.final_answer_text.strip():
                return
            if not self._tool_seen:
                return
            self._ack_spoken = True
        self.ack_ms = self._elapsed_ms()
        self._enqueue(TOOL_PROGRESS_ACK, "acknowledgement")
        try:
            from listen.logging_util import log_event

            log_event(
                "tts",
                "tts.tool_progress_ack",
                level="INFO",
                ack=TOOL_PROGRESS_ACK,
                min_tool_ack_ms=self.cfg.min_tool_ack_ms,
            )
        except Exception:
            pass

    def on_tool_started(self, tool: str = "") -> None:
        del tool
        with self._lock:
            self._tool_seen = True
            self._tool_started_at = time.perf_counter()
        self.safe.on_tool_boundary()
        if not self.cfg.enabled or not self.cfg.tool_progress_ack:
            return
        # Delay ack so fast tools can complete without spoken filler.
        self._cancel_tool_ack_timer()
        delay_s = max(0.05, float(self.cfg.min_tool_ack_ms) / 1000.0)
        timer = threading.Timer(delay_s, self._speak_tool_progress_ack)
        timer.daemon = True
        self._tool_ack_timer = timer
        timer.start()

    def on_tool_completed(self, *, request_id: str = "", state: str = "") -> None:
        del request_id, state
        if not self.cfg.enabled or self._cancelled:
            return
        # Fast tool: discard pending ack before it becomes audible.
        started = self._tool_started_at
        elapsed_ms = (
            (time.perf_counter() - started) * 1000.0 if started is not None else None
        )
        if elapsed_ms is not None and elapsed_ms < float(self.cfg.min_tool_ack_ms):
            self._cancel_tool_ack_timer()
            try:
                self.queue.drop_pending_acknowledgements(reason="fast_tool")
            except Exception:
                pass
            try:
                from listen.logging_util import log_event

                log_event(
                    "tts",
                    "tts.tool_ack_skipped_fast",
                    level="INFO",
                    elapsed_ms=round(elapsed_ms, 1),
                    min_tool_ack_ms=self.cfg.min_tool_ack_ms,
                )
            except Exception:
                pass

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
        from context.output_policy import looks_non_english_prose

        for sentence in self.safe.pop_speech_sentences():
            # Do not speak non-English fragments; final policy/recovery owns audio.
            if looks_non_english_prose(sentence):
                try:
                    from listen.logging_util import log_event

                    log_event(
                        "tts",
                        "tts.skip_non_english_fragment",
                        level="WARNING",
                        preview=sentence[:160],
                    )
                except Exception:
                    pass
                continue
            self._enqueue(sentence, "fragment")

    def reset_speech_counters(self) -> None:
        """Clear soft budgets (e.g. after language-recovery reseat)."""
        self._spoken_sentence_count = 0
        self._spoken_char_count = 0

    def complete(self, *, model_output: str = "") -> None:
        with self._lock:
            self._completed = True
        if self._ack_timer is not None:
            self._ack_timer.cancel()
            self._ack_timer = None
        self._cancel_tool_ack_timer()
        try:
            self.queue.drop_pending_acknowledgements(reason="final_ready")
        except Exception:
            pass
        self.safe.reconcile_final(model_output)
        # Speak any held/buffered remainder - final path must not silent-truncate.
        remaining = self.safe.flush_remaining_speech()
        for part in remaining:
            self._enqueue(part, "final", force=True)
        diverges = False
        try:
            diverges = bool(self.safe.speech_plan_diverges(model_output))
        except Exception:
            diverges = False
        if diverges:
            try:
                from listen.logging_util import log_event

                log_event(
                    "tts",
                    "tts.stream_final_conflict",
                    level="WARNING",
                    spoken_len=len(self.safe.coverage_text() or ""),
                    final_len=len(model_output or ""),
                    committed_len=len(self.safe.committed_text or ""),
                    note="final differs materially from planned speech; speak remainder only",
                )
            except Exception:
                pass
        # Cover accepted display/output not yet spoken (budget wall during stream).
        gap = self.safe.unspoken_remainder(model_output)
        if gap:
            try:
                from listen.logging_util import log_event

                log_event(
                    "tts",
                    "tts.stream_final_reconcile",
                    level="INFO",
                    gap_len=len(gap),
                    spoken_len=len(self.safe.coverage_text() or ""),
                    final_len=len(model_output or ""),
                    diverges=diverges,
                )
            except Exception:
                pass
            self._enqueue(gap, "final", force=True)
        elif model_output and not self.safe.spoken_chunks and self.cfg.enabled:
            # Entire answer finished inside grace with no sentence split yet.
            self._enqueue(model_output, "final", force=True)
        snap = self.queue.snapshot()
        if snap.get("first_audio_ms") is not None:
            self.first_audio_ms = snap["first_audio_ms"]
        # Close the half-duplex turn only after playback drains (not on queue gaps).
        if self.cfg.enabled:
            self.queue.mark_speech_turn_complete(reason="scheduler_complete")

    def cancel(self, *, release_gate: bool = True) -> None:
        with self._lock:
            self._cancelled = True
        if self._ack_timer is not None:
            self._ack_timer.cancel()
            self._ack_timer = None
        self._cancel_tool_ack_timer()
        self.queue.cancel(release_gate=release_gate)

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
            "first_say_start_ms": snap.get("first_say_start_ms"),
            "speech_completed_ms": snap.get("speech_completed_ms"),
            "spoken_text": snap.get("spoken_text") or self.safe.spoken_text,
            "display_len": len(self.safe.display_text),
            "final_len": len(self.safe.final_answer_text),
            "provisional_len": len(self.safe.provisional_text),
            "ack_spoken": self._ack_spoken,
            "tool_seen": self._tool_seen,
            "voice": snap.get("voice"),
            "voice_lang": self._voice_lang,
            "spoken_sentence_count": self._spoken_sentence_count,
        }
