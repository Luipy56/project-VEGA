"""Optional speech capture + isolated MLX Whisper worker.

The main VEGA process never imports ``mlx_whisper``. Recording uses a lazy
``sounddevice`` import only when the user starts a Whisper-mode recording.
Transcription runs in a short-lived subprocess (``speech.whisper_worker``).
"""

from __future__ import annotations

from speech.manager import MODE_DICTATION, MODE_WHISPER, SpeechManager, speech_deps_status

__all__ = [
    "MODE_DICTATION",
    "MODE_WHISPER",
    "SpeechManager",
    "speech_deps_status",
]
