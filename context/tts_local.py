"""Replaceable local macOS TTS backend (say). Disabled unless explicitly enabled."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable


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
        self._lock = threading.Lock()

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
        with self._lock:
            self.stop()
            try:
                self._proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except OSError:
                self._proc = None
                return False
            proc = self._proc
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
        self._started_at: float | None = None

    def configure_turn(self, *, conversation_id: str, epoch: int) -> None:
        with self._lock:
            self._conversation_id = conversation_id
            self._epoch = epoch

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
            # Nonduplicate: reserve text at enqueue time (avoid race with worker).
            if text in self._seen:
                return False
            self._seen.add(text)
            self._q.append(item)
            if self._started_at is None:
                self._started_at = time.perf_counter()
        self._wake.set()
        self.start()
        return True

    def cancel(self) -> None:
        with self._lock:
            self._q.clear()
            self._cancel.set()
            self._wake.set()
        self.backend.stop()

    def reset(self, *, reason: str = "reset") -> None:
        del reason
        self.cancel()
        with self._lock:
            self._spoken.clear()
            self._seen.clear()
            self._first_audio_at = None
            self._started_at = None
            self._cancel.clear()

    def new_conversation(self, *, conversation_id: str, epoch: int) -> None:
        self.reset(reason="new_conversation")
        self.configure_turn(conversation_id=conversation_id, epoch=epoch)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "queued": len(self._q),
                "spoken_count": len(self._spoken),
                "spoken_text": " ".join(self._spoken),
                "first_audio_ms": (
                    None
                    if self._first_audio_at is None or self._started_at is None
                    else round((self._first_audio_at - self._started_at) * 1000.0, 1)
                ),
                "epoch": self._epoch,
                "conversation_id": self._conversation_id,
                "backend": self.backend.name,
                "available": self.backend.available(),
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
                    epoch = self._epoch
                    cid = self._conversation_id
                if item.conversation_id and cid and item.conversation_id != cid:
                    continue
                if item.conversation_id and item.epoch != epoch:
                    continue
                if self._first_audio_at is None:
                    self._first_audio_at = time.perf_counter()
                ok = self.backend.speak(item.text, cancel_event=self._cancel)
                if ok:
                    with self._lock:
                        self._spoken.append(item.text)
                if self._cancel.is_set():
                    break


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
