import Foundation

/// Experiment-only wake gate (brief §4): wake may appear anywhere.
/// Production VEGA uses start-anchored matching in listen/wake.py — do not sync blindly.
struct WakeDecision {
    let activated: Bool
    let command: String?
    let reason: String
}

enum WakeGate {
    static let wake = "vega"

    static func extractCommand(_ text: String, minChars: Int = 2) -> WakeDecision {
        let raw = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if raw.isEmpty {
            return WakeDecision(activated: false, command: nil, reason: "empty")
        }

        // Whole-word, case-insensitive search for VEGA.
        let pattern = try! NSRegularExpression(
            pattern: #"(?i)(?<![A-Za-z0-9_])vega(?![A-Za-z0-9_])"#
        )
        let range = NSRange(raw.startIndex..<raw.endIndex, in: raw)
        guard let match = pattern.firstMatch(in: raw, range: range) else {
            return WakeDecision(activated: false, command: nil, reason: "no_wake")
        }

        guard let swiftRange = Range(match.range, in: raw) else {
            return WakeDecision(activated: false, command: nil, reason: "no_wake")
        }

        var rest = String(raw[..<swiftRange.lowerBound]) + String(raw[swiftRange.upperBound...])
        rest = rest.trimmingCharacters(in: .whitespacesAndNewlines)
        let punct = CharacterSet(charactersIn: #""'«»¿¡.,:;!?-"#)
        while let first = rest.unicodeScalars.first, punct.contains(first) {
            rest.removeFirst()
        }
        while let last = rest.unicodeScalars.last, punct.contains(last) {
            rest.removeLast()
        }
        rest = rest.trimmingCharacters(in: .whitespacesAndNewlines)

        if rest.isEmpty {
            return WakeDecision(activated: false, command: nil, reason: "wake_only")
        }
        if rest.count < minChars {
            return WakeDecision(activated: false, command: nil, reason: "too_short")
        }
        return WakeDecision(activated: true, command: rest, reason: "ok")
    }
}
