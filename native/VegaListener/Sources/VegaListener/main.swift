import AVFoundation
import Foundation
import Speech

/// On-device / Apple Speech continuous listener for Project VEGA.
/// JSON lines on stdout = IPC only.
/// Diagnostics: JSONL to --log-file (or VEGA_LISTENER_LOG), not duplicated on stderr.

final class Listener: NSObject, SFSpeechRecognizerDelegate {
    private let localeId: String
    private let silenceSeconds: Double
    private let maxUtteranceSeconds: Double
    private let onDevice: Bool
    private let logFileURL: URL?

    private let engine = AVAudioEngine()
    private var recognizer: SFSpeechRecognizer?
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private var lastSpeechAt = Date()
    private var utteranceStartedAt: Date?
    private var latestText = ""
    private var running = false
    private let queue = DispatchQueue(label: "vega.listener")
    private var silenceTimer: DispatchSourceTimer?
    private var restarting = false
    private var sessionId = 0
    private var intentionalCancel = false
    private let logLock = NSLock()

    init(localeId: String, silenceSeconds: Double, maxUtteranceSeconds: Double, onDevice: Bool, logFile: String?) {
        self.localeId = localeId
        self.silenceSeconds = silenceSeconds
        self.maxUtteranceSeconds = maxUtteranceSeconds
        self.onDevice = onDevice
        if let logFile, !logFile.isEmpty {
            self.logFileURL = URL(fileURLWithPath: logFile)
        } else if let env = ProcessInfo.processInfo.environment["VEGA_LISTENER_LOG"], !env.isEmpty {
            self.logFileURL = URL(fileURLWithPath: env)
        } else {
            self.logFileURL = nil
        }
        super.init()
    }

    func emitIPC(_ obj: [String: Any]) {
        guard let data = try? JSONSerialization.data(withJSONObject: obj, options: []),
              let line = String(data: data, encoding: .utf8) else { return }
        fputs(line + "\n", stdout)
        fflush(stdout)
    }


    private let maxLogBytes: UInt64 = {
        if let env = ProcessInfo.processInfo.environment["VEGA_LOG_MAX_BYTES"],
           let v = UInt64(env) {
            return v
        }
        return 2 * 1024 * 1024
    }()
    private let logKeepCount: Int = {
        if let env = ProcessInfo.processInfo.environment["VEGA_LOG_KEEP"],
           let v = Int(env) {
            return max(1, v)
        }
        return 3
    }()

    private func rotateLogFileIfNeeded(_ url: URL) {
        let fm = FileManager.default
        guard let attrs = try? fm.attributesOfItem(atPath: url.path),
              let size = attrs[.size] as? UInt64,
              size >= maxLogBytes else { return }
        let keep = logKeepCount
        func rotated(_ n: Int) -> URL {
            URL(fileURLWithPath: url.path + ".\(n)")
        }
        try? fm.removeItem(at: rotated(keep))
        if keep >= 2 {
            for i in stride(from: keep - 1, through: 1, by: -1) {
                let src = rotated(i)
                let dst = rotated(i + 1)
                if fm.fileExists(atPath: src.path) {
                    try? fm.removeItem(at: dst)
                    try? fm.moveItem(at: src, to: dst)
                }
            }
        }
        let first = rotated(1)
        try? fm.removeItem(at: first)
        try? fm.moveItem(at: url, to: first)
        fm.createFile(atPath: url.path, contents: nil)
    }

    func logEvent(_ event: String, level: String = "INFO", _ fields: [String: Any] = [:]) {
        var payload: [String: Any] = [
            "ts": ISO8601DateFormatter().string(from: Date()),
            "level": level,
            "component": "vega_listener",
            "event": event,
            "pid": ProcessInfo.processInfo.processIdentifier,
            "session_id": sessionId,
            "state": running ? (restarting ? "RESTARTING" : "LISTENING") : "STOPPED",
        ]
        for (k, v) in fields { payload[k] = v }
        guard let data = try? JSONSerialization.data(withJSONObject: payload, options: []),
              let line = String(data: data, encoding: .utf8) else { return }
        if let url = logFileURL {
            logLock.lock()
            defer { logLock.unlock() }
            let dir = url.deletingLastPathComponent()
            try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            if !FileManager.default.fileExists(atPath: url.path) {
                FileManager.default.createFile(atPath: url.path, contents: nil)
            }
            rotateLogFileIfNeeded(url)
            if let handle = try? FileHandle(forWritingTo: url) {
                defer { try? handle.close() }
                handle.seekToEndOfFile()
                if let d = (line + "\n").data(using: .utf8) {
                    handle.write(d)
                }
            }
        }
    }

    func start() {
        queue.async {
            if self.running { return }
            self.running = true
            self.intentionalCancel = false
            self.logEvent("listener.ready", level: "INFO", ["locale": self.localeId, "on_device": self.onDevice])
            self.requestAllAccessThenListen()
        }
    }

    func stop() {
        queue.async {
            self.intentionalCancel = true
            self.logEvent("listener.cancel_requested", level: "INFO", ["reason": "stop"])
            self.teardown(emitState: true)
        }
    }

    private func requestAllAccessThenListen() {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized:
            self.requestSpeechThenListen()
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .audio) { granted in
                self.queue.async {
                    if granted {
                        self.requestSpeechThenListen()
                    } else {
                        self.emitIPC([
                            "type": "error",
                            "recoverable": false,
                            "message": "Microphone permission denied for vega-listener. Enable it in System Settings → Privacy & Security → Microphone.",
                        ])
                        self.logEvent("listener.fatal_error", level: "ERROR", ["reason": "mic_denied"])
                        self.running = false
                    }
                }
            }
        default:
            self.emitIPC([
                "type": "error",
                "recoverable": false,
                "message": "Microphone permission denied for vega-listener. Enable it in System Settings → Privacy & Security → Microphone.",
            ])
            self.logEvent("listener.fatal_error", level: "ERROR", ["reason": "mic_denied"])
            self.running = false
        }
    }

    private func requestSpeechThenListen() {
        let speechStatus = SFSpeechRecognizer.authorizationStatus()
        switch speechStatus {
        case .authorized:
            self.beginSession()
            self.emitIPC(["type": "state", "state": "listening", "locale": self.localeId])
            self.logEvent("listener.recognition_started", level: "INFO")
        case .notDetermined:
            SFSpeechRecognizer.requestAuthorization { status in
                self.queue.async {
                    guard status == .authorized else {
                        self.emitIPC([
                            "type": "error",
                            "recoverable": false,
                            "message": "Speech Recognition permission denied for vega-listener. Enable it in System Settings → Privacy & Security → Speech Recognition.",
                        ])
                        self.logEvent("listener.fatal_error", level: "ERROR", ["reason": "speech_denied"])
                        self.running = false
                        return
                    }
                    self.beginSession()
                    self.emitIPC(["type": "state", "state": "listening", "locale": self.localeId])
                    self.logEvent("listener.recognition_started", level: "INFO")
                }
            }
        case .denied, .restricted:
            self.emitIPC([
                "type": "error",
                "recoverable": false,
                "message": "Speech Recognition permission denied for vega-listener. Enable it in System Settings → Privacy & Security → Speech Recognition.",
            ])
            self.logEvent("listener.fatal_error", level: "ERROR", ["reason": "speech_denied"])
            self.running = false
        @unknown default:
            self.emitIPC([
                "type": "error",
                "recoverable": false,
                "message": "Speech Recognition status unknown (\(speechStatus.rawValue)).",
            ])
            self.running = false
        }
    }

    private func beginSession() {
        teardownSessionOnly(intentional: true)
        restarting = false
        intentionalCancel = false
        if !running { return }

        sessionId += 1
        let thisSession = sessionId

        let locale = Locale(identifier: localeId)
        let recognizer = SFSpeechRecognizer(locale: locale)
        self.recognizer = recognizer
        recognizer?.delegate = self

        guard let recognizer, recognizer.isAvailable else {
            emitIPC([
                "type": "error",
                "recoverable": false,
                "message": "Speech recognizer unavailable for locale \(localeId). Install the language in System Settings.",
            ])
            running = false
            return
        }

        if onDevice {
            if #available(macOS 10.15, *) {
                if recognizer.supportsOnDeviceRecognition == false {
                    emitIPC([
                        "type": "error",
                        "recoverable": false,
                        "message": "On-device speech recognition is not available for \(localeId). Install language assets, pick another locale, or disable on-device mode in Settings.",
                    ])
                    running = false
                    return
                }
            }
        }

        let request = SFSpeechAudioBufferRecognitionRequest()
        request.shouldReportPartialResults = true
        // Bias recognition toward the assistant name without changing wake matching.
        // Re-applied on every beginSession() (including silence restarts).
        request.contextualStrings = [
            "Vega",
            "Jarvis",
            "Oye Vega",
            "Oye Jarvis",
            "Hey Vega",
            "Hey Jarvis",
            "Escúchame Vega",
            "Escúchame Jarvis",
            "Escucha Vega",
            "Escucha Jarvis",
            "escucha esto",
            "Escúchame",
            "he terminado",
            "cancela",
        ]
        if onDevice {
            request.requiresOnDeviceRecognition = true
        }
        if #available(macOS 13, *) {
            request.addsPunctuation = true
        }
        self.request = request
        logEvent(
            "listener.contextual_strings",
            level: "DEBUG",
            [
                "count": request.contextualStrings.count,
                "on_device": onDevice,
                "locale": localeId,
            ]
        )

        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0 else {
            emitIPC([
                "type": "error",
                "recoverable": false,
                "message": "Audio input format invalid (sampleRate=0). Check microphone permissions / default input device.",
            ])
            running = false
            return
        }

        input.removeTap(onBus: 0)
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buffer, _ in
            self?.request?.append(buffer)
        }

        do {
            try AVAudioSessionConfigure()
            engine.prepare()
            try engine.start()
            logEvent("listener.audio_ready", level: "INFO", ["sample_rate": format.sampleRate])
        } catch {
            emitIPC([
                "type": "error",
                "recoverable": true,
                "message": "Audio engine failed: \(error.localizedDescription)",
            ])
            running = false
            return
        }

        lastSpeechAt = Date()
        utteranceStartedAt = nil
        latestText = ""
        armSilenceTimer()

        task = recognizer.recognitionTask(with: request) { [weak self] result, error in
            guard let self else { return }
            self.queue.async {
                // Ignore stale callbacks from an older session.
                guard thisSession == self.sessionId else { return }

                if let result {
                    let text = result.bestTranscription.formattedString
                        .trimmingCharacters(in: .whitespacesAndNewlines)
                    if !text.isEmpty {
                        self.lastSpeechAt = Date()
                        if self.utteranceStartedAt == nil { self.utteranceStartedAt = Date() }
                        self.latestText = text
                        self.emitIPC([
                            "type": result.isFinal ? "final" : "partial",
                            "text": text,
                            "is_final": result.isFinal,
                            "session_id": thisSession,
                        ])
                        if result.isFinal {
                            self.scheduleRestart(reason: "final")
                        }
                    }
                }
                if let error {
                    let ns = error as NSError
                    self.handleRecognitionError(ns, session: thisSession)
                }
            }
        }
    }

    private func handleRecognitionError(_ ns: NSError, session: Int) {
        guard session == sessionId else { return }

        let domain = ns.domain
        let code = ns.code

        // Intentional cancel during our restart/stop — not a fatal IPC error.
        if intentionalCancel || restarting || code == 301 {
            let intentional = intentionalCancel || restarting || code == 301 && restarting
            logEvent(
                "listener.recognition_cancelled",
                level: intentional || code == 301 ? "DEBUG" : "WARNING",
                [
                    "domain": domain,
                    "code": code,
                    "intentional": intentionalCancel || restarting,
                    "message": ns.localizedDescription,
                ]
            )
            if code == 301 && (intentionalCancel || restarting) {
                // Expected. Restart path already scheduled or stop in progress.
                return
            }
            if code == 301 && running && !restarting {
                // Unexpected cancel while we wanted to keep listening → recover.
                emitIPC([
                    "type": "error",
                    "recoverable": true,
                    "intentional": false,
                    "domain": domain,
                    "code": code,
                    "session_id": session,
                    "message": "recognition error \(domain) \(code): \(ns.localizedDescription)",
                ])
                scheduleRestart(reason: "unexpected_301")
                return
            }
            if restarting || intentionalCancel {
                return
            }
        }

        // No speech / connection blips — normal continuous-listen churn.
        let noSpeech = (domain == "kAFAssistantErrorDomain" && (code == 1110 || code == 1101 || code == 1107 || code == 216))
            || (domain == "NSOSStatusErrorDomain")
        if noSpeech {
            logEvent(
                "listener.recognition_failed",
                level: "DEBUG",
                ["domain": domain, "code": code, "recoverable": true, "reason": "no_speech_or_transient"]
            )
            if running {
                scheduleRestart(reason: "transient_\(code)")
            }
            return
        }

        logEvent(
            "listener.recognition_failed",
            level: "WARNING",
            ["domain": domain, "code": code, "message": ns.localizedDescription]
        )
        emitIPC([
            "type": "error",
            "recoverable": true,
            "intentional": false,
            "domain": domain,
            "code": code,
            "session_id": session,
            "message": "recognition error \(domain) \(code): \(ns.localizedDescription)",
        ])
        if running {
            scheduleRestart(reason: "error_\(code)")
        }
    }


    private func armSilenceTimer() {
        silenceTimer?.cancel()
        let timer = DispatchSource.makeTimerSource(queue: queue)
        timer.schedule(deadline: .now() + 0.25, repeating: 0.25)
        timer.setEventHandler { [weak self] in
            guard let self, self.running else { return }
            if let started = self.utteranceStartedAt,
               Date().timeIntervalSince(started) > self.maxUtteranceSeconds {
                self.emitIPC(["type": "endpoint", "text": self.latestText, "session_id": self.sessionId])
                self.scheduleRestart(reason: "max-utterance")
                return
            }
            let silence = Date().timeIntervalSince(self.lastSpeechAt)
            if silence >= self.silenceSeconds, self.utteranceStartedAt != nil, !self.latestText.isEmpty {
                self.emitIPC(["type": "endpoint", "text": self.latestText, "session_id": self.sessionId])
                self.logEvent("listener.silence_timeout", level: "DEBUG", ["silence_s": silence])
                self.scheduleRestart(reason: "silence")
            }
        }
        timer.resume()
        silenceTimer = timer
    }

    private func scheduleRestart(reason: String) {
        guard running, !restarting else { return }
        restarting = true
        intentionalCancel = true
        logEvent("listener.restart_requested", level: "INFO", ["reason": reason, "session_id": sessionId])
        teardownSessionOnly(intentional: true)
        queue.asyncAfter(deadline: .now() + 0.25) { [weak self] in
            guard let self, self.running else { return }
            self.intentionalCancel = false
            self.beginSession()
            if self.running {
                self.emitIPC(["type": "state", "state": "listening", "locale": self.localeId])
                self.logEvent("listener.recovery_succeeded", level: "INFO", ["reason": reason])
            }
        }
    }

    private func teardownSessionOnly(intentional: Bool) {
        silenceTimer?.cancel()
        silenceTimer = nil
        if intentional {
            intentionalCancel = true
        }
        task?.cancel()
        task = nil
        request?.endAudio()
        request = nil
        if engine.isRunning {
            engine.inputNode.removeTap(onBus: 0)
            engine.stop()
        }
        utteranceStartedAt = nil
    }

    private func teardown(emitState: Bool) {
        running = false
        restarting = false
        teardownSessionOnly(intentional: true)
        if emitState {
            emitIPC(["type": "state", "state": "stopped"])
            logEvent("listener.stopped", level: "INFO")
        }
    }
}

func AVAudioSessionConfigure() throws {}

let args = CommandLine.arguments
var locale = "es_ES"
var silence = 1.0
var maxUtt = 12.0
var onDevice = true
var logFile: String? = nil
var i = 1
while i < args.count {
    let a = args[i]
    if a == "--locale", i + 1 < args.count { locale = args[i + 1]; i += 2; continue }
    if a == "--silence", i + 1 < args.count { silence = Double(args[i + 1]) ?? silence; i += 2; continue }
    if a == "--max-utterance", i + 1 < args.count { maxUtt = Double(args[i + 1]) ?? maxUtt; i += 2; continue }
    if a == "--log-file", i + 1 < args.count { logFile = args[i + 1]; i += 2; continue }
    if a == "--on-device", i + 1 < args.count {
        let v = args[i + 1].lowercased()
        onDevice = !(v == "false" || v == "0" || v == "no" || v == "off")
        i += 2
        continue
    }
    i += 1
}

let listener = Listener(
    localeId: locale,
    silenceSeconds: silence,
    maxUtteranceSeconds: maxUtt,
    onDevice: onDevice,
    logFile: logFile
)
listener.emitIPC([
    "type": "state",
    "state": "ready",
    "locale": locale,
    "engine": "SFSpeechRecognizer",
    "on_device": onDevice,
])
listener.logEvent("app.started", level: "INFO", ["locale": locale, "on_device": onDevice])

DispatchQueue.global(qos: .userInitiated).async {
    while let line = readLine(strippingNewline: true) {
        let cmd = line.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        switch cmd {
        case "start": listener.start()
        case "stop": listener.stop()
        case "quit", "exit":
            listener.stop()
            exit(0)
        default:
            listener.logEvent("listener.unknown_command", level: "DEBUG", ["command": cmd])
        }
    }
    listener.stop()
    exit(0)
}

RunLoop.main.run()
