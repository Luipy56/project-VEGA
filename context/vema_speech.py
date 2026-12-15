"""Host-authored VEMA speech via Qwen3-TTS Reference B (VEGA 0.0.130)."""

from __future__ import annotations

import uuid
from typing import Any, Mapping


def speak_vema_host_text(
    text: str,
    *,
    prompt_config: Mapping[str, Any] | None,
    user_text: str = "",
) -> bool:
    """Enqueue concise English VEMA text on the real SpeechScheduler pipeline.

    Returns True when speech was queued. Empty text is a no-op (returns False).
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return False
    # Keep spoken ACKs short for voice.
    if len(cleaned) > 500:
        cleaned = cleaned[:497] + "..."
    try:
        from context.speech_scheduler import SpeechScheduler, TTSConfig
        from context.tts_local import get_speech_queue
    except Exception:
        return False

    cfg = TTSConfig.from_prompt_config(
        dict(prompt_config) if isinstance(prompt_config, Mapping) else None
    )
    if not cfg.enabled:
        return False

    q = get_speech_queue()
    # Advance epoch so MQ wait cannot attach to a stale drained Future.
    try:
        q.cancel(release_gate=False)
    except Exception:
        pass
    snap = q.snapshot()
    epoch = int(snap.get("epoch") or 0)
    turn_id = uuid.uuid4().hex[:12]
    cid = f"vema-{turn_id}"
    try:
        q.configure_turn(conversation_id=cid, epoch=epoch)
    except Exception:
        pass

    speech = SpeechScheduler(
        user_text=user_text or cleaned,
        conversation_id=cid,
        turn_id=turn_id,
        epoch=epoch,
        cfg=cfg,
        queue=q,
    )
    speech.complete(model_output=cleaned)
    return True


def speak_vema_summary(
    summary: str,
    *,
    prompt_config: Mapping[str, Any] | None,
    user_text: str = "",
) -> bool:
    """Speak a short English VEMA summary only (never full candidate dumps)."""
    cleaned = (summary or "").strip()
    if not cleaned:
        return False
    # Hard cap for voice — structured details belong in Aqua.
    if len(cleaned) > 220:
        cleaned = cleaned[:217] + "..."
    return speak_vema_host_text(
        cleaned, prompt_config=prompt_config, user_text=user_text
    )
