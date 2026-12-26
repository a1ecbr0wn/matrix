//! Writes the Swift and Kotlin code for a built `matrix-mobile`, with the version of UniFFI the library was built with.

/// Run UniFFI's own command line.
fn main() {
    uniffi::uniffi_bindgen_main()
}
