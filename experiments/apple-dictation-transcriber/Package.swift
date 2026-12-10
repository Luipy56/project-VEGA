// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "DictationPoC",
    platforms: [
        .macOS(.v15), // builds on 15; runtime DictationTranscriber requires 26+
    ],
    targets: [
        .executableTarget(
            name: "DictationPoC",
            path: "Sources/DictationPoC"
        ),
    ]
)
