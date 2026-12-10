import AVFoundation
import Foundation
import Speech

/// On-device continuous listener for Project VEGA (macOS 14+/15).
/// Speaks JSON lines on stdout. Commands on stdin: start | stop | quit
///
/// Patterns inspired by openclaw/Swabble (MIT), but uses SFSpeechRecognizer
/// because SpeechAnalyzer requires macOS 26 and this host is macOS 15.x.

final class Listener: NSObject, SFSpeechRecognizerDelegate {
    private let localeId: String
    private let silenceSeconds: Double
    private let maxUtteranceSeconds: Double
    private let engine = AVAudioEngine()
    private var recognizer: SFSpeechRecognizer?
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private var lastSpeechAt = Date()
    private var utteranceStartedAt: Date?
    private var lastEmitted = ""
    private var running = false
    private let queue = DispatchQueue(label: "vega.listener")
    private var silenceTimer: DispatchSourceTimer?

    init(localeId: String, silenceSeconds: Double, maxUtteranceSeconds: Double) {
        self.localeId = localeId
        self.silenceSeconds = silenceSeconds
        self.maxUtteranceSeconds = maxUtteranceSeconds
        super.init()
    }

    func emit(_ obj: [String: Any]) {
        guard let data = try? JSONSerialization.data(withJSONObject: obj, options: []),
              let line = String(data: data, encoding: .utf8) else { return }
        fputs(line + "\n", stdout)
        fflush(stdout)
    }

    func start() {
        queue.async {
            if self.running { return }
            self.running = true
            self.prepareRecognizer()
            self.beginSession()
            self.emit(["type": "state", "state": "listening", "locale": self.localeId])
        }
    }

    func stop() {
        queue.async {
            self.teardown(emitState: true)
        }
    }

    private func prepareRecognizer() {
        let locale = Locale(identifier: localeId)
        recognizer = SFSpeechRecognizer(locale: locale)
        recognizer?.delegate = self
        recognizer?.supportsOnDeviceRecognition = true
    }

    private func beginSession() {
        teardownSessionOnly()

        guard let recognizer, recognizer.isAvailable else {
            emit(["type": "error", "message": "Speech recognizer unavailable for \(localeId)"])
            running = false
            return
        }

        SFSpeechRecognizer.requestAuthorization { [weak self] status in
            guard let self else { return }
            self.queue.async {
                guard status == .authorized else {
                    self.emit(["type": "error", "message": "Speech authorization denied (\(status.rawValue)). Enable Microphone + Speech Recognition for VEGA."])
                    self.running = false
                    return
                }
                self.startEngine(recognizer: recognizer)
            }
        }
    }

    private func startEngine(recognizer: SFSpeechRecognizer) {
        let request = SFSpeechAudioBufferRecognitionRequest()
        request.shouldReportPartialResults = true
        request.requiresOnDeviceRecognition = true
        if #available(macOS 13, *) {
            request.addsPunctuation = true
        }
        self.request = request

        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        input.removeTap(onBus: 0)
        input.installTap(onBus: 0, bufferSize: 2048, format: format) { [weak self] buffer, _ in
            self?.request?.append(buffer)
        }

        engine.prepare()
        do {
            try engine.start()
        } catch {
            emit(["type": "error", "message": "Audio engine failed: \(error.localizedDescription)"])
            running = false
            return
        }

        lastSpeechAt = Date()
        utteranceStartedAt = nil
        lastEmitted = ""
        armSilenceTimer()

        task = recognizer.recognitionTask(with: request) { [weak self] result, error in
            guard let self else { return }
            self.queue.async {
                if let result {
                    let text = result.bestTranscription.formattedString.trimmingCharacters(in: .whitespacesAndNewlines)
                    if !text.isEmpty {
                        self.lastSpeechAt = Date()
                        if self.utteranceStartedAt == nil { self.utteranceStartedAt = Date() }
                        self.emit([
                            "type": result.isFinal ? "final" : "partial",
                            "text": text,
                            "is_final": result.isFinal,
                        ])
                        if result.isFinal {
                            self.lastEmitted = text
                            self.restartSessionSoon()
                        }
                    }
                }
                if let error {
                    let ns = error as NSError
                    // 1110 / 203 often mean session ended — restart if still running
                    self.emit(["type": "debug", "message": "recognition error \(ns.domain) \(ns.code): \(ns.localizedDescription)"])
                    if self.running {
                        self.restartSessionSoon()
                    }
                }
            }
        }
    }

    private func armSilenceTimer() {
        silenceTimer?.cancel()
        let timer = DispatchSource.makeTimerSource(queue: queue)
        timer.schedule(deadline: .now() + 0.2, repeating: 0.2)
        timer.setEventHandler { [weak self] in
            guard let self, self.running else { return }
            let silence = Date().timeIntervalSince(self.lastSpeechAt)
            if let started = self.utteranceStartedAt, Date().timeIntervalSince(started) > self.maxUtteranceSeconds {
                self.emit(["type": "timeout", "message": "max utterance"])
                self.restartSessionSoon()
                return
            }
            // Endpoint after silence only if we had speech and a partial exists
            if silence >= self.silenceSeconds, self.utteranceStartedAt != nil, !self.lastEmitted.isEmpty {
                // already emitted finals via recognizer; reset utterance tracking
                self.utteranceStartedAt = nil
            } else if silence >= self.silenceSeconds, self.utteranceStartedAt != nil {
                self.emit(["type": "endpoint", "text": self.lastEmitted])
                self.restartSessionSoon()
            }
        }
        timer.resume()
        silenceTimer = timer
    }

    private func restartSessionSoon() {
        guard running else { return }
        teardownSessionOnly()
        // brief gap then new recognition task
        queue.asyncAfter(deadline: .now() + 0.15) { [weak self] in
            guard let self, self.running else { return }
            self.beginSession()
        }
    }

    private func teardownSessionOnly() {
        silenceTimer?.cancel()
        silenceTimer = nil
        task?.cancel()
        task = nil
        request?.endAudio()
        request = nil
        if engine.isRunning {
            engine.inputNode.removeTap(onBus: 0)
            engine.stop()
        }
        utteranceStartedAt = nil
        lastEmitted = ""
    }

    private func teardown(emitState: Bool) {
        running = false
        teardownSessionOnly()
        if emitState {
            emit(["type": "state", "state": "stopped"])
        }
    }
}

func readLineNonBlocking() -> String? {
    // blocking readline is fine on a dedicated stdin thread
    return readLine(strippingNewline: true)
}

let args = CommandLine.arguments
var locale = "en_US"
var silence = 1.0
var maxUtt = 12.0
var i = 1
while i < args.count {
    let a = args[i]
    if a == "--locale", i + 1 < args.count { locale = args[i + 1]; i += 2; continue }
    if a == "--silence", i + 1 < args.count { silence = Double(args[i + 1]) ?? silence; i += 2; continue }
    if a == "--max-utterance", i + 1 < args.count { maxUtt = Double(args[i + 1]) ?? maxUtt; i += 2; continue }
    i += 1
}

let listener = Listener(localeId: locale, silenceSeconds: silence, maxUtteranceSeconds: maxUtt)
listener.emit(["type": "state", "state": "ready", "locale": locale, "engine": "SFSpeechRecognizer"])

let stdinQueue = DispatchQueue(label: "vega.listener.stdin")
stdinQueue.async {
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
