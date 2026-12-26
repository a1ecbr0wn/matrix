#!/bin/sh
# Builds the library for this Mac, writes its Swift code, and runs tests/main.swift against a stand-in board. Needs no
# phone or simulator.

set -eu
cd "$(dirname "$0")/../.."
target=$(cargo metadata --format-version 1 --no-deps | plutil -extract target_directory raw -o - -)
out="$target/swift-test"
mkdir -p "$out"

cargo build --package matrix-mobile --lib --example stub_board
cargo run --quiet --package matrix-mobile --features bindgen --bin uniffi-bindgen -- \
    generate "$target/debug/libmatrix_mobile.a" --language swift --out-dir "$out" --no-format
swiftc -o "$out/tests" -I "$out" -Xcc -fmodule-map-file="$out/MatrixCoreFFI.modulemap" \
    "$out/MatrixCore.swift" mobile/ios/tests/main.swift "$target/debug/libmatrix_mobile.a"

# The stand-in board prints its URL and runs until its input closes, which is when this script ends.
rm -f "$out/input" "$out/url"
mkfifo "$out/input"
"$target/debug/examples/stub_board" <"$out/input" >"$out/url" &
exec 3>"$out/input"
while [ ! -s "$out/url" ] && kill -0 $!; do sleep 0.1; done
"$out/tests" "$(cat "$out/url")"
