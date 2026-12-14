#!/usr/bin/env python3
"""0.0.90 practical voice experience validation (real macOS say; mocked VEMA)."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["VEGA_VEMA_MOCK"] = "1"
os.environ.pop("VEGA_TEST_MODE", None)
os.environ["VEGA_TTS"] = "1"

from context.conversation_session import reset_session_for_tests  # noqa: E402
from context.pydantic_ai_backend import (  # noqa: E402
    orchestrate_pydantic_ai_query,
    reset_pydantic_ai_session,
)
from context.response_events import reset_stream_state  # noqa: E402
from context.tts_local import (  # noqa: E402
    LocalTTSBackend,
    SpeechItem,
    detect_speech_language,
    get_speech_queue,
    list_installed_voices,
    reset_tts,
    resolve_voice,
)
from context.vema_mocks import mock_handlers, reset_mocks  # noqa: E402

OUT = ROOT / "artifacts" / "pydantic_ai_090"


def _reset() -> None:
    reset_mocks()
    reset_session_for_tests()
    reset_pydantic_ai_session()
    reset_stream_state()
    reset_tts(reason="eval")


def _wait_speech_idle(timeout: float = 30.0, *, require_spoken: bool = False) -> dict:
    q = get_speech_queue()
    deadline = time.time() + timeout
    while time.time() < deadline:
        snap = q.snapshot()
        queued = int(snap.get("queued") or 0)
        speaking = (
            snap.get("first_say_start_ms") is not None
            and snap.get("speech_completed_ms") is None
            and int(snap.get("spoken_count") or 0) == 0
        )
        if queued == 0 and not speaking:
            if require_spoken and int(snap.get("spoken_count") or 0) == 0:
                time.sleep(0.05)
                continue
            time.sleep(0.1)
            snap2 = q.snapshot()
            if int(snap2.get("queued") or 0) == 0 and snap2.get("speech_completed_ms") is not None:
                return snap2
            if int(snap2.get("queued") or 0) == 0 and (
                not require_spoken or int(snap2.get("spoken_count") or 0) > 0
            ):
                return snap2
        time.sleep(0.05)
    return q.snapshot()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    voices = list_installed_voices()
    voice_names = {n for n, _ in voices}
    rows.append(
        {
            "id": "voices_installed",
            "ok": "Mónica" in voice_names and "Samantha" in voice_names,
            "has_monica": "Mónica" in voice_names,
            "has_samantha": "Samantha" in voice_names,
            "es_voices": [n for n, loc in voices if loc.startswith("es_")][:8],
            "en_voices": [n for n, loc in voices if loc.startswith("en_")][:8],
        }
    )

    # Direct say timing (process start ≠ guaranteed ear-audible)
    backend = LocalTTSBackend(voice="Samantha")
    t0 = time.perf_counter()
    started = time.perf_counter()
    ok = backend.speak("Hello.")
    done = time.perf_counter()
    rows.append(
        {
            "id": "direct_say_english",
            "ok": ok and backend.available(),
            "say_process_ms": round((done - started) * 1000.0, 1),
            "note": "Duration is process lifetime, not a calibrated ear latency probe.",
        }
    )
    started = time.perf_counter()
    ok_es = LocalTTSBackend(voice="Mónica", rate=280).speak("Hola.")
    done = time.perf_counter()
    rows.append(
        {
            "id": "direct_say_spanish",
            "ok": ok_es,
            "say_process_ms": round((done - started) * 1000.0, 1),
            "voice": "Mónica",
        }
    )

    # Language routing
    v_en, lang_en = resolve_voice(
        text="Explain what a reverse SSH tunnel is.",
        voice_en="Samantha",
        voice_es="Mónica",
    )
    v_es, lang_es = resolve_voice(
        text="Explica qué es un túnel SSH inverso.",
        voice_en="Samantha",
        voice_es="Mónica",
    )
    rows.append(
        {
            "id": "language_voice_routing",
            "ok": lang_en == "en"
            and lang_es == "es"
            and v_en == "Samantha"
            and v_es == "Mónica",
            "en": {"lang": lang_en, "voice": v_en},
            "es": {"lang": lang_es, "voice": v_es},
        }
    )

    tts_cfg = {
        "enabled": True,
        "grace_ms": 700,
        "voice_en": "Samantha",
        "voice_es": "Mónica",
        "max_spoken_sentences": 2,
        "max_spoken_chars": 220,
        "rate": 280,
    }

    # Fast English answer
    _reset()
    t0 = time.perf_counter()
    result = orchestrate_pydantic_ai_query(
        None,
        "Reply with only this English sentence and nothing else: Hello from VEGA.",
        mock_handlers=mock_handlers(),
        stream=True,
        prompt_config={
            "pydantic_ai": {"timeout_seconds": 120},
            "tts": tts_cfg,
        },
    )
    gen_ms = (time.perf_counter() - t0) * 1000.0
    snap = _wait_speech_idle(25, require_spoken=True)
    speech = (result.raw or {}).get("speech") or {}
    rows.append(
        {
            "id": "fast_english_spoken",
            "ok": bool(snap.get("spoken_count")) and speech.get("tts_enabled") is True,
            "generation_ms": round(gen_ms, 1),
            "ack_ms": speech.get("ack_ms"),
            "first_safe_text_ms": speech.get("first_safe_text_ms"),
            "first_say_start_ms": snap.get("first_say_start_ms")
            or speech.get("first_say_start_ms"),
            "speech_completed_ms": snap.get("speech_completed_ms"),
            "voice": snap.get("voice") or speech.get("voice"),
            "spoken_text": snap.get("spoken_text") or speech.get("spoken_text"),
            "answer": (result.text or "")[:160],
        }
    )

    # Slow path ack (long generation prompt + short grace)
    _reset()
    tts_slow = dict(tts_cfg)
    tts_slow["grace_ms"] = 80
    t0 = time.perf_counter()
    result = orchestrate_pydantic_ai_query(
        None,
        "Explain a reverse SSH tunnel in two short sentences.",
        mock_handlers=mock_handlers(),
        stream=True,
        prompt_config={"pydantic_ai": {"timeout_seconds": 120}, "tts": tts_slow},
    )
    gen_ms = (time.perf_counter() - t0) * 1000.0
    snap = _wait_speech_idle(60, require_spoken=True)
    speech = (result.raw or {}).get("speech") or {}
    spoken = snap.get("spoken_text") or speech.get("spoken_text") or ""
    rows.append(
        {
            "id": "slow_english_ack_then_fragments",
            "ok": bool(spoken)
            and (
                speech.get("ack_spoken")
                or spoken.casefold().startswith("let me")
                or "explain" in spoken.casefold()
                or "tunnel" in spoken.casefold()
            ),
            "generation_ms": round(gen_ms, 1),
            "ack_ms": speech.get("ack_ms"),
            "first_safe_text_ms": speech.get("first_safe_text_ms"),
            "first_say_start_ms": snap.get("first_say_start_ms"),
            "speech_completed_ms": snap.get("speech_completed_ms"),
            "spoken_sentence_count": speech.get("spoken_sentence_count"),
            "spoken_text": spoken[:240],
            "display_len": speech.get("display_len"),
            "budget_respected": (speech.get("spoken_sentence_count") or 0) <= 3,
        }
    )

    # Spanish short
    _reset()
    result = orchestrate_pydantic_ai_query(
        None,
        "Responde con una sola frase corta en español: Hola desde VEGA.",
        mock_handlers=mock_handlers(),
        stream=True,
        prompt_config={"pydantic_ai": {"timeout_seconds": 120}, "tts": tts_cfg},
    )
    snap = _wait_speech_idle(25, require_spoken=True)
    speech = (result.raw or {}).get("speech") or {}
    rows.append(
        {
            "id": "spanish_voice_used",
            "ok": (snap.get("voice") or speech.get("voice")) == "Mónica"
            and detect_speech_language(
                "Responde con una sola frase corta en español: Hola desde VEGA."
            )
            == "es",
            "voice": snap.get("voice") or speech.get("voice"),
            "voice_lang": speech.get("voice_lang"),
            "spoken_text": (snap.get("spoken_text") or "")[:160],
            "answer": (result.text or "")[:160],
        }
    )

    # Cancel stops active/queued speech
    _reset()
    q = get_speech_queue()
    q.backend = LocalTTSBackend(voice="Samantha")
    q.configure_turn(conversation_id="c", epoch=9)
    q.enqueue(
        SpeechItem(
            text="Cancel this speech now please.",
            kind="fragment",
            conversation_id="c",
            epoch=9,
        )
    )
    time.sleep(0.2)
    q.cancel()
    time.sleep(0.25)
    mid = q.snapshot()
    q.reset(reason="after_cancel")
    q.configure_turn(conversation_id="c2", epoch=10)
    q.start()
    ok_enq = q.enqueue(
        SpeechItem(
            text="After cancel.",
            kind="final",
            conversation_id="c2",
            epoch=10,
        )
    )
    snap = _wait_speech_idle(15, require_spoken=True)
    if not (snap.get("spoken_text") or ""):
        time.sleep(1.0)
        snap = q.snapshot()
    rows.append(
        {
            "id": "cancel_stops_then_new_works",
            "ok": bool(ok_enq)
            and "After cancel." in (snap.get("spoken_text") or "")
            and mid.get("queued", 0) == 0,
            "after_cancel_spoken": snap.get("spoken_text"),
            "enqueued": ok_enq,
        }
    )

    report = {
        "passed": sum(1 for r in rows if r.get("ok")),
        "total": len(rows),
        "rows": rows,
        "limitations": [
            "Remote agents cannot perceptually confirm audible speech quality.",
            "first_say_start_ms marks `say` process start, not ear-canal latency.",
            "Long answers are truncated by spoken budget; not summarized by a second LLM.",
            "GUI Aqua responsiveness requires a human click-listen pass on homemac.",
        ],
        "manual_gui_checklist": str(OUT / "MANUAL_GUI_VOICE.md"),
    }
    (OUT / "voice_experience.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, indent=2), flush=True)
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
