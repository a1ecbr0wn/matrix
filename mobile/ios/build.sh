#!/bin/sh
# Builds the library for the iPhone and its simulator, and puts it and its Swift code in the MatrixCore package.
# Needs Xcode, and the Rust targets named below. The simulator's half is for Apple silicon only, so an app that uses
# the package has to leave x86_64 out of its simulator builds (EXCLUDED_ARCHS).

set -eu
cd "$(dirname "$0")/../.."
target=$(cargo metadata --format-version 1 --no-deps | plutil -extract target_directory raw -o - -)
package=mobile/ios/MatrixCore
generated="$target/swift"
framework="$package/MatrixCoreFFI.xcframework"

# The same minimum as Package.swift.
export IPHONEOS_DEPLOYMENT_TARGET=17.0
cargo build --release --package matrix-mobile --lib --target aarch64-apple-ios --target aarch64-apple-ios-sim

cargo run --quiet --package matrix-mobile --features bindgen --bin uniffi-bindgen -- \
    generate "$target/aarch64-apple-ios/release/libmatrix_mobile.a" --language swift --out-dir "$generated" --no-format
# In a folder of its own, so that it cannot clash with the module map of another package in the same app.
mkdir -p "$generated/headers/MatrixCoreFFI" "$package/Sources/MatrixCore"
cp "$generated/MatrixCoreFFI.h" "$generated/headers/MatrixCoreFFI/"
cp "$generated/MatrixCoreFFI.modulemap" "$generated/headers/MatrixCoreFFI/module.modulemap"
cp "$generated/MatrixCore.swift" "$package/Sources/MatrixCore/"

# xcodebuild will not replace a framework. This one is always made here, and git ignores it.
if [ -d "$framework" ]; then rm -r "$framework"; fi
xcodebuild -create-xcframework \
    -library "$target/aarch64-apple-ios/release/libmatrix_mobile.a" -headers "$generated/headers" \
    -library "$target/aarch64-apple-ios-sim/release/libmatrix_mobile.a" -headers "$generated/headers" \
    -output "$framework"
echo "built $package"
