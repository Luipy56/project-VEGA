import AVFoundation
import Foundation
import Speech

/// On-device continuous listener for Project VEGA (macOS 14+/15).
/// JSON lines on stdout. Commands on stdin: start | stop | quit
///
/// Requires BOTH:
/// - Microphone access
/// - Speech Recognition access (separate TCC prompt from Microphone)

final class Listener: NSObject, SFSpeechRecognizerDelegate {
    private let localeId: String
    private let silenceSeconds: Double
    private let maxUtteranceSeconds: Double
    private let onDevice: Bool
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

    init(localeId: String, silenceSeconds: Double, maxUtteranceSeconds: Double, onDevice: Bool) {
        self.localeId = localeId
        self.silenceSeconds = silenceSeconds
        self.maxUtteranceSeconds = maxUtteranceSeconds
        self.onDevice = onDevice
        super.init()
    }

    func emit(_ obj: [String: Any]) {
        guard let data = try? JSONSerialization.data(withJSONObject: obj, options: []),
              let line = String(data: data, encoding: .utf8) else { return }
        fputs(line + "\n", stdout)
        fflush(stdout)
        if let type = obj["type"] as? String, type == "error" || type == "debug" {
            if let message = obj["message"] as? String {
                fputs("vega-listener: \(message)\n", stderr)
                fflush(stderr)
            }
        }
    }

    func start() {
        queue.async {
            if self.running { return }
            self.running = true
            self.requestAllAccessThenListen()
        }
    }

    func stop() {
        queue.async {
            self.teardown(emitState: true)
        }
    }

    private func requestAllAccessThenListen() {
        // Microphone first
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized:
            self.requestSpeechThenListen()
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .audio) { granted in
                self.queue.async {
                    if granted {
                        self.requestSpeechThenListen()
                    } else {
                        self.emit(["type": "error", "message": "Microphone permission denied for vega-listener. Enable it in System Settings → Privacy & Security → Microphone."])
                        self.running = false
                    }
                }
            }
        default:
            self.emit(["type": "error", "message": "Microphone permission denied for vega-listener. Enable it in System Settings → Privacy & Security → Microphone."])
            self.running = false
        }
    }

    private func requestSpeechThenListen() {
        let speechStatus = SFSpeechRecognizer.authorizationStatus()
        switch speechStatus {
        case .authorized:
            self.beginSession()
            self.emit(["type": "state", "state": "listening", "locale": self.localeId])
        case .notDetermined:
            SFSpeechRecognizer.requestAuthorization { status in
                self.queue.async {
                    guard status == .authorized else {
                        self.emit(["type": "error", "message": "Speech Recognition permission denied for vega-listener. Enable it in System Settings → Privacy & Security → Speech Recognition."])
                        self.running = false
                        return
                    }
                    self.beginSession()
                    self.emit(["type": "state", "state": "listening", "locale": self.localeId])
                }
            }
        case .denied, .restricted:
            self.emit(["type": "error", "message": "Speech Recognition permission denied for vega-listener. Enable it in System Settings → Privacy & Security → Speech Recognition (allow vega-listener / Terminal / Python as shown)."])
            self.running = false
        @unknown default:
            self.emit(["type": "error", "message": "Speech Recognition status unknown (\(speechStatus.rawValue))."])
            self.running = false
        }
    }

    private func beginSession() {
        teardownSessionOnly()
        restarting = false

        let locale = Locale(identifier: localeId)
        let recognizer = SFSpeechRecognizer(locale: locale)
        self.recognizer = recognizer
        recognizer?.delegate = self

        guard let recognizer, recognizer.isAvailable else {
            emit(["type": "error", "message": "Speech recognizer unavailable for locale \(localeId). Install the language in System Settings → Keyboard → Dictation / Spoken Content."])
            running = false
            return
        }

        if onDevice {
            if #available(macOS 10.15, *) {
                if recognizer.supportsOnDeviceRecognition == false {
                    emit(["type": "error", "message": "On-device speech recognition is not available for \(localeId). Install language assets, pick another locale, or disable on-device mode in Settings."])
                    running = false
                    return
                }
            }
        }

        let request = SFSpeechAudioBufferRecognitionRequest()
        request.shouldReportPartialResults = true
        if onDevice {
            request.requiresOnDeviceRecognition = true
        }
        if #available(macOS 13, *) {
            request.addsPunctuation = true
        }
        self.request = request

        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0 else {
            emit(["type": "error", "message": "Audio input format invalid (sampleRate=0). Check microphone permissions / default input device."])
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
        } catch {
            emit(["type": "error", "message": "Audio engine failed: \(error.localizedDescription)"])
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
                if let result {
                    let text = result.bestTranscription.formattedString
                        .trimmingCharacters(in: .whitespacesAndNewlines)
                    if !text.isEmpty {
                        self.lastSpeechAt = Date()
                        if self.utteranceStartedAt == nil { self.utteranceStartedAt = Date() }
                        self.latestText = text
                        self.emit([
                            "type": result.isFinal ? "final" : "partial",
                            "text": text,
                            "is_final": result.isFinal,
                        ])
                        if result.isFinal {
                            self.scheduleRestart(reason: "final")
                        }
                    }
                }
                if let error {
                    let ns = error as NSError
                    // Common transient end-of-stream codes — restart quietly.
                    let transient = (ns.domain == "kAFAssistantErrorDomain" && (ns.code == 1110 || ns.code == 1101 || ns.code == 216))
                        || (ns.domain == "NSOSStatusErrorDomain")
                    if transient {
                        self.emit(["type": "debug", "message": "recognition transient \(ns.domain)/\(ns.code); restarting"])
                        self.scheduleRestart(reason: "transient")
                    } else {
                        self.emit(["type": "error", "message": "recognition error \(ns.domain) \(ns.code): \(ns.localizedDescription)"])
                        if self.running {
                            self.scheduleRestart(reason: "error")
                        }
                    }
                }
            }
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
                self.emit(["type": "endpoint", "text": self.latestText])
                self.scheduleRestart(reason: "max-utterance")
                return
            }
            let silence = Date().timeIntervalSince(self.lastSpeechAt)
            if silence >= self.silenceSeconds, self.utteranceStartedAt != nil, !self.latestText.isEmpty {
                self.emit(["type": "endpoint", "text": self.latestText])
                self.scheduleRestart(reason: "silence")
            }
        }
        timer.resume()
        silenceTimer = timer
    }

    private func scheduleRestart(reason: String) {
        guard running, !restarting else { return }
        restarting = true
        emit(["type": "debug", "message": "restart (\(reason))"])
        teardownSessionOnly()
        queue.asyncAfter(deadline: .now() + 0.2) { [weak self] in
            guard let self, self.running else { return }
            self.beginSession()
        }
    }

    private func teardownSessionOnly() {
        silenceTimer?.cancel()
        silenceTimer = nil
        task?.finish()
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
        teardownSessionOnly()
        if emitState {
            emit(["type": "state", "state": "stopped"])
        }
    }
}

/// AVAudioSession is iOS-oriented; on macOS we only need the engine. Keep helper for clarity.
func AVAudioSessionConfigure() throws {}

func readLineNonBlocking() -> String? {
    return readLine(strippingNewline: true)
}

let args = CommandLine.arguments
var locale = "es_ES"
var silence = 1.0
var maxUtt = 12.0
var onDevice = true
var i = 1
while i < args.count {
    let a = args[i]
    if a == "--locale", i + 1 < args.count { locale = args[i + 1]; i += 2; continue }
    if a == "--silence", i + 1 < args.count { silence = Double(args[i + 1]) ?? silence; i += 2; continue }
    if a == "--max-utterance", i + 1 < args.count { maxUtt = Double(args[i + 1]) ?? maxUtt; i += 2; continue }
    if a == "--on-device", i + 1 < args.count {
        let v = args[i + 1].lowercased()
        onDevice = !(v == "false" || v == "0" || v == "no" || v == "off")
        i += 2
        continue
    }
    i += 1
}

let listener = Listener(localeId: locale, silenceSeconds: silence, maxUtteranceSeconds: maxUtt, onDevice: onDevice)
listener.emit(["type": "state", "state": "ready", "locale": locale, "engine": "SFSpeechRecognizer"])

DispatchQueue.global(qos: .userInitiated).async {
    while let line = readLineNonBlocking() {
        let cmd = line.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        switch cmd {
        case "start": listener.start()
        case "stop": listener.stop()
        case "quit", "exit":
            listener.stop()
            exit(0)
        default:
            listener.emit(["type": "debug", "message": "unknown command: \(cmd)"])
        }
    }
    listener.stop()
    exit(0)
}

RunLoop.main.run()
