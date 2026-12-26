// swift-tools-version: 6.0
// The library for the iPhone app. Run ../build.sh first: it makes the XCFramework and the Swift code named here.

import PackageDescription

let package = Package(
    name: "MatrixCore",
    platforms: [.iOS(.v17)],
    products: [.library(name: "MatrixCore", targets: ["MatrixCore"])],
    targets: [
        .binaryTarget(name: "MatrixCoreFFI", path: "MatrixCoreFFI.xcframework"),
        .target(name: "MatrixCore", dependencies: ["MatrixCoreFFI"], swiftSettings: [.swiftLanguageMode(.v5)]),
    ]
)
