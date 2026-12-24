//! Release numbers: the header the board names its release in, and reading, comparing and writing them.

/// The header in which the board names the release it runs, on every authenticated answer.
pub const RELEASE_HEADER: &str = "X-Matrix-Release";

/// The (major, minor, patch) of a release such as `v0.4.0` or `0.4.0`, or `None` for any other text. Compare two
/// with `<` and `>`.
pub fn parse(text: &str) -> Option<(u64, u64, u64)> {
    let mut parts = text.strip_prefix('v').unwrap_or(text).split('.');
    let mut number = || {
        let part = parts.next()?;
        if part.is_empty() || !part.bytes().all(|b| b.is_ascii_digit()) {
            return None;
        }
        part.parse::<u64>().ok()
    };
    let release = (number()?, number()?, number()?);
    parts.next().is_none().then_some(release)
}

/// The release `(major, minor, patch)` written as a tag, such as `v0.4.0`.
pub fn tag((major, minor, patch): (u64, u64, u64)) -> String {
    format!("v{major}.{minor}.{patch}")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_release_is_read_with_or_without_the_v() {
        assert_eq!(parse("v0.4.0"), Some((0, 4, 0)));
        assert_eq!(parse("0.4.0"), Some((0, 4, 0)));
    }

    #[test]
    fn a_release_is_written_as_a_tag() {
        assert_eq!(tag((0, 5, 12)), "v0.5.12");
        assert_eq!(parse("0.5.12").map(tag).as_deref(), Some("v0.5.12"));
    }

    #[test]
    fn releases_compare_by_number_not_by_text() {
        assert!(parse("v0.3.10") > parse("v0.3.9"));
        assert!(parse("v0.10.0") > parse("v0.9.0"));
    }

    #[test]
    fn text_that_is_not_a_release_is_none() {
        for text in [
            "",
            "v",
            "latest",
            "v1.2",
            "v1.2.3.4",
            "v1.2.x",
            "v-1.2.3",
            "v1..3",
            "v1.2.3 ",
            "\u{1b}[31mv9.0.0",
            "v99999999999999999999.0.0",
        ] {
            assert_eq!(parse(text), None, "{text:?}");
        }
    }
}
