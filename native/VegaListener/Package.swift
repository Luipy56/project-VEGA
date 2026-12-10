// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "VegaListener",
    platforms: [.macOS(.v14)],
    products: [
        .executable(name: "vega-listener", targets: ["VegaListener"])
    ],
    targets: [
        .executableTarget(
            name: "VegaListener",
            path: "Sources/VegaListener"
        )
    ]
)
