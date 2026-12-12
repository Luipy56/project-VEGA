"""In-process on-device speech listener using Apple Speech + AVAudioEngine.

Runs inside the VEGA/Python process so Microphone and Speech Recognition
TCC prompts attach to the same app the user launched (./run.sh → Python),
instead of a separate vega-listener binary that needs its own permissions.

IMPORTANT: never block the Cocoa main thread waiting for TCC dialogs.
Permission waits and session setup run on a background thread so the
UI runloop can show Allow sheets and stay responsive.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

OnEvent = Callable[[dict[str, Any]], None]


class InProcessAppleListener:
    def __init__(
        self,
        *,
        locale: str = "en_US",
        silence_seconds: float = 1.0,
        max_utterance_seconds: float = 12.0,
        on_event: OnEvent | None = None,
    ) -> None:
        self.locale = locale
        self.silence_seconds = silence_seconds
        self.max_utterance_seconds = max_utterance_seconds
        self.on_event = on_event
        self._running = False
        self._lock = threading.Lock()
        self._engine = None
        self._recognizer = None
        self._request = None
        self._task = None
        self._latest = ""
        self._utt_started = 0.0
        self._last_speech = 0.0
        self._watch = None
        self._restarting = False
        self._start_thread: threading.Thread | None = None

    @property
    def available(self) -> bool:
        try:
            import Speech  # noqa: F401
            import AVFoundation  # noqa: F401
            return True
        except Exception:
            return False

    @property
    def pid(self) -> int | None:
        # Same process — expose no child pid.
        return None if not self._running else __import__("os").getpid()

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            if not self.available:
                raise RuntimeError(
                    "Apple Speech PyObjC missing. Run: .venv/bin/pip install pyobjc-framework-Speech"
                )
            self._running = True
        self._emit({"type": "state", "state": "starting", "locale": self.locale})
        # Always background: TCC completion handlers need a live main runloop.
        t = threading.Thread(target=self._start_pipeline, name="vega-listen-start", daemon=True)
        self._start_thread = t
        t.start()

    def stop(self) -> None:
        with self._lock:
            self._running = False
        self._teardown_session()
        self._emit({"type": "state", "state": "stopped"})

    def shutdown(self) -> None:
        self.stop()

    def _emit(self, event: dict[str, Any]) -> None:
        if not self.on_event:
            return
        try:
            self.on_event(event)
        except Exception:
            pass

    def _start_pipeline(self) -> None:
        """Auth + audio session. Must NOT run on the Cocoa main thread."""
        try:
            if not self._ensure_permissions():
                return
            if not self._running:
                return
            self._begin_session()
        except Exception as exc:  # noqa: BLE001
            self._running = False
            self._emit({"type": "error", "message": f"Listener start failed: {exc}"})

    def _ensure_permissions(self) -> bool:
        import AVFoundation
        import Speech

        # Mic permission
        status = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(
            AVFoundation.AVMediaTypeAudio
        )
        if status == AVFoundation.AVAuthorizationStatusDenied:
            self._running = False
            self._emit(
                {
                    "type": "error",
                    "message": "Microphone denied for Python. System Settings → Privacy & Security → Microphone → enable Python / Terminal.",
                }
            )
            return False
        if status == AVFoundation.AVAuthorizationStatusNotDetermined:
            sem = threading.Event()
            granted_box = {"ok": False}

            def _cb(granted: bool) -> None:
                granted_box["ok"] = bool(granted)
                sem.set()

            AVFoundation.AVCaptureDevice.requestAccessForMediaType_completionHandler_(
                AVFoundation.AVMediaTypeAudio, _cb
            )
            # Wait off-main so the Allow sheet can run on the main runloop.
            if not sem.wait(timeout=120):
                self._running = False
                self._emit({"type": "error", "message": "Microphone permission timed out."})
                return False
            if not granted_box["ok"]:
                self._running = False
                self._emit({"type": "error", "message": "Microphone permission not granted."})
                return False

        # Speech permission
        sp = Speech.SFSpeechRecognizer.authorizationStatus()
        if sp == Speech.SFSpeechRecognizerAuthorizationStatusDenied:
            self._running = False
            self._emit(
                {
                    "type": "error",
                    "message": "Speech Recognition denied for Python. System Settings → Privacy & Security → Speech Recognition → enable Python / Terminal.",
                }
            )
            return False
        if sp == Speech.SFSpeechRecognizerAuthorizationStatusNotDetermined:
            sem = threading.Event()
            box = {"status": sp}

            def _scb(st: int) -> None:
                box["status"] = st
                sem.set()

            Speech.SFSpeechRecognizer.requestAuthorization_(_scb)
            if not sem.wait(timeout=120):
                self._running = False
                self._emit({"type": "error", "message": "Speech Recognition permission timed out."})
                return False
            if box["status"] != Speech.SFSpeechRecognizerAuthorizationStatusAuthorized:
                self._running = False
                self._emit(
                    {
                        "type": "error",
                        "message": "Speech Recognition permission not granted.",
                    }
                )
                return False
        return True

    def _begin_session(self) -> None:
        import AVFoundation
        import Speech
        from Foundation import NSLocale

        self._teardown_session()
        self._restarting = False
        if not self._running:
            return

        locale = NSLocale.alloc().initWithLocaleIdentifier_(self.locale)
        recognizer = Speech.SFSpeechRecognizer.alloc().initWithLocale_(locale)
        if recognizer is None or not recognizer.isAvailable():
            self._running = False
            self._emit(
                {
                    "type": "error",
                    "message": f"Speech recognizer unavailable for {self.locale}. Install language assets in System Settings.",
                }
            )
            return
        if hasattr(recognizer, "supportsOnDeviceRecognition") and not recognizer.supportsOnDeviceRecognition():
            self._running = False
            self._emit(
                {
                    "type": "error",
                    "message": f"On-device recognition unsupported for {self.locale}.",
                }
            )
            return

        request = Speech.SFSpeechAudioBufferRecognitionRequest.alloc().init()
        request.setShouldReportPartialResults_(True)
        try:
            request.setContextualStrings_(["Vega", "Oye Vega", "Hey Vega"])
        except Exception:
            pass
        request.setRequiresOnDeviceRecognition_(True)
        try:
            request.setAddsPunctuation_(True)
        except Exception:
            pass

        engine = AVFoundation.AVAudioEngine.alloc().init()
        input_node = engine.inputNode()
        fmt = input_node.outputFormatForBus_(0)
        if fmt is None or fmt.sampleRate() <= 0:
            self._running = False
            self._emit(
                {
                    "type": "error",
                    "message": "Invalid audio input format. Check default microphone.",
                }
            )
            return

        self._recognizer = recognizer
        self._request = request
        self._engine = engine
        self._latest = ""
        self._utt_started = 0.0
        self._last_speech = time.time()

        def _tap(buffer, when) -> None:  # noqa: ANN001
            req = self._request
            if req is not None:
                req.appendAudioPCMBuffer_(buffer)

        input_node.installTapOnBus_bufferSize_format_block_(0, 1024, fmt, _tap)

        def _on_result(result, error) -> None:  # noqa: ANN001
            if result is not None:
                text = str(result.bestTranscription().formattedString()).strip()
                if text:
                    now = time.time()
                    self._last_speech = now
                    if not self._utt_started:
                        self._utt_started = now
                    self._latest = text
                    self._emit(
                        {
                            "type": "final" if result.isFinal() else "partial",
                            "text": text,
                            "is_final": bool(result.isFinal()),
                        }
                    )
                    if result.isFinal():
                        self._schedule_restart("final")
            if error is not None:
                msg = str(error)
                self._emit({"type": "debug", "message": f"recognition: {msg}"})
                if self._running:
                    self._schedule_restart("error")

        self._task = recognizer.recognitionTaskWithRequest_resultHandler_(request, _on_result)
        if not engine.startAndReturnError_(None):
            self._running = False
            self._emit({"type": "error", "message": "AVAudioEngine failed to start."})
            self._teardown_session()
            return

        self._emit({"type": "state", "state": "listening", "locale": self.locale})
        self._start_watchdog()

    def _start_watchdog(self) -> None:
        if self._watch and self._watch.is_alive():
            return

        def _loop() -> None:
            while self._running:
                time.sleep(0.25)
                if not self._running:
                    break
                if self._utt_started and self._latest:
                    silence = time.time() - self._last_speech
                    lived = time.time() - self._utt_started
                    if lived >= self.max_utterance_seconds or silence >= self.silence_seconds:
                        self._emit({"type": "endpoint", "text": self._latest})
                        self._schedule_restart("silence")

        self._watch = threading.Thread(target=_loop, name="vega-listen-watch", daemon=True)
        self._watch.start()

    def _schedule_restart(self, reason: str) -> None:
        if not self._running or self._restarting:
            return
        self._restarting = True
        self._emit({"type": "debug", "message": f"restart ({reason})"})

        def _restart() -> None:
            time.sleep(0.2)
            if not self._running:
                return
            try:
                self._begin_session()
            except Exception as exc:  # noqa: BLE001
                self._emit({"type": "error", "message": f"Listener restart failed: {exc}"})

        threading.Thread(target=_restart, name="vega-listen-restart", daemon=True).start()

    def _teardown_session(self) -> None:
        try:
            if self._engine is not None:
                try:
                    self._engine.inputNode().removeTapOnBus_(0)
                except Exception:
                    pass
                try:
                    self._engine.stop()
                except Exception:
                    pass
        except Exception:
            pass
        try:
            if self._request is not None:
                self._request.endAudio()
        except Exception:
            pass
        try:
            if self._task is not None:
                self._task.cancel()
        except Exception:
            pass
        self._engine = None
        self._request = None
        self._task = None
        self._recognizer = None
        self._utt_started = 0.0
        self._latest = ""
