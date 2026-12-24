//! Telling the user that the board runs a newer release than this tool.

use matrix_core::release::parse;

/// The one-line note for a user whose tool is release `tool` (such as `0.3.5`) and whose board says it runs `board`
/// (such as `v0.4.0`):
/// ``note: board v0.4.0; matrixctl v0.3.5; run `matrixctl update cli` to update to the latest version``.
/// `None` when the board's release is not newer, or when either is not a release number. The release is printed from
/// its parsed numbers, so nothing the board sent is copied into the terminal as it came.
pub fn newer_board(tool: &str, board: &str) -> Option<String> {
    let tool = parse(tool)?;
    let board = parse(board)?;
    (board > tool).then(|| {
        format!(
            "note: board v{}.{}.{}; matrixctl v{}.{}.{}; run `matrixctl update cli` to update to the latest version",
            board.0, board.1, board.2, tool.0, tool.1, tool.2
        )
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_newer_board_gets_the_note() {
        assert_eq!(
            newer_board("0.3.5", "v0.4.0").as_deref(),
            Some(
                "note: board v0.4.0; matrixctl v0.3.5; run `matrixctl update cli` to update to the latest version"
            )
        );
    }

    #[test]
    fn releases_compare_by_number_not_by_text() {
        assert!(newer_board("0.3.9", "v0.3.10").is_some());
        assert!(newer_board("0.9.0", "v0.10.0").is_some());
        assert!(newer_board("0.3.10", "v0.3.9").is_none());
    }

    #[test]
    fn an_equal_or_older_board_gets_no_note() {
        assert_eq!(newer_board("0.3.5", "v0.3.5"), None);
        assert_eq!(newer_board("0.3.5", "v0.3.4"), None);
        assert_eq!(newer_board("1.0.0", "v0.9.9"), None);
    }

    #[test]
    fn text_that_is_not_a_release_gets_no_note() {
        for board in [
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
        ] {
            assert_eq!(newer_board("0.3.5", board), None, "{board:?}");
        }
        assert_eq!(newer_board("dev", "v9.0.0"), None);
    }

    #[test]
    fn a_number_too_large_to_hold_gets_no_note() {
        assert_eq!(newer_board("0.3.5", "v99999999999999999999.0.0"), None);
    }
}
