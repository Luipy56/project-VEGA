import Foundation

enum AnalyzerSession {
    static func runLivePoCSync(locale: String) -> Int32 {
        if #available(macOS 26.0, *) {
            fputs(
                """
                analyzer: macOS 26+ API branch reachable.
                Research stub only in this commit — wire DictationTranscriber + SpeechAnalyzer + mic next.
                locale: \(locale)

                """,
                stderr
            )
            return 0
        }
        return Compatibility.gateOrExplain()
    }
}
