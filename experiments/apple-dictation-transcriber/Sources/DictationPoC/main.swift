import Foundation

// Entry point for the DictationTranscriber experiment.
// On macOS < 26 this binary only prints the compatibility gate and exits 2.

var locale = "es_ES"
var selfTestWake = false
var i = 1
let args = CommandLine.arguments
while i < args.count {
    let a = args[i]
    if a == "--locale", i + 1 < args.count {
        locale = args[i + 1]
        i += 2
        continue
    }
    if a == "--self-test-wake" {
        selfTestWake = true
        i += 1
        continue
    }
    if a == "--offline-check" {
        // Documented for macOS 26+ runs; ignored on blocked hosts aside from a note.
        fputs("note: --offline-check is meaningful only after DictationTranscriber runs on macOS 26+\n", stderr)
        i += 1
        continue
    }
    i += 1
}

if selfTestWake {
    let cases: [(String, Bool, String?)] = [
        ("VEGA, abre Chrome", true, "abre Chrome"),
        ("Abre Chrome, VEGA", true, "Abre Chrome"),
        ("Sube el volumen", false, nil),
        ("VEGA", false, nil),
    ]
    var failed = 0
    for (input, expectOn, expectCmd) in cases {
        let d = WakeGate.extractCommand(input)
        let cmdOk = (expectCmd == nil) || (d.command == expectCmd)
        let ok = d.activated == expectOn && cmdOk
        fputs("wake-test \(ok ? "OK" : "FAIL"): \(input) => activated=\(d.activated) command=\(d.command ?? "nil") reason=\(d.reason)\n", stderr)
        if !ok { failed += 1 }
    }
    exit(failed == 0 ? 0 : 1)
}

fputs("dictation-poc: locale=\(locale) macos=\(Compatibility.macosVersionString)\n", stderr)
let code = Compatibility.gateOrExplain()
if code != 0 {
    exit(code)
}

// macOS 26+ branch — live analyzer not fully wired in this research checkout.
exit(AnalyzerSession.runLivePoCSync(locale: locale))
