import Foundation

enum CompatibilityReport: Codable {
    case ready(macos: String, note: String)
    case blocked(macos: String, reason: String)
}

enum Compatibility {
    static var macosVersionString: String {
        ProcessInfo.processInfo.operatingSystemVersionString
    }

    /// SpeechAnalyzer / DictationTranscriber ship with the macOS 26 SDK.
    static var apiAvailableAtCompileTime: Bool {
        #if swift(>=6.0)
        if #available(macOS 26.0, *) {
            return true
        }
        #endif
        return false
    }

    static func gateOrExplain() -> Int32 {
        let ver = macosVersionString
        if #available(macOS 26.0, *) {
            fputs("compat: OK — macOS 26+ API branch reachable (\(ver))\n", stderr)
            return 0
        }
        fputs(
            """
            compat: BLOCKED
            installed: \(ver)
            required: macOS 26.0+ for SpeechAnalyzer / DictationTranscriber
            action: upgrade OS (or run this experiment on a macOS 26 host)
            production Always Listening (SFSpeechRecognizer) is unaffected

            """,
            stderr
        )
        return 2
    }
}
