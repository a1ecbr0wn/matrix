//! Choosing the API version both sides speak.

use crate::client::Error;

/// The API versions this tool speaks.
pub const SUPPORTED: &[u32] = &[1];

/// The highest version in both lists, or an error that says which side to upgrade.
pub fn negotiate(board: &[u32], tool: &[u32]) -> Result<u32, Error> {
    if let Some(common) = board.iter().filter(|v| tool.contains(v)).max() {
        return Ok(*common);
    }
    let sides = format!("the board serves API versions {board:?} and matrixctl speaks {tool:?}");
    let tool_min = tool.iter().min();
    let tool_max = tool.iter().max();
    let advice = match (board.iter().min(), board.iter().max()) {
        (Some(min), _) if Some(min) > tool_max => "upgrade matrixctl",
        (_, Some(max)) if Some(max) < tool_min => "upgrade the board's software",
        (None, _) | (_, None) => "upgrade the board's software",
        _ => "upgrade matrixctl or the board's software",
    };
    Err(Error::Incompatible(format!("{sides}: {advice}")))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn highest_common_version_wins() {
        assert_eq!(negotiate(&[1, 2, 3], &[2, 3, 4]).unwrap(), 3);
        assert_eq!(negotiate(&[1], &[1]).unwrap(), 1);
    }

    #[test]
    fn newer_board_means_upgrade_the_tool() {
        let message = negotiate(&[2, 3], &[1]).unwrap_err().to_string();
        assert!(
            message.contains("[2, 3]") && message.contains("[1]"),
            "{message}"
        );
        assert!(message.contains("upgrade matrixctl"), "{message}");
    }

    #[test]
    fn older_board_means_upgrade_the_board() {
        let message = negotiate(&[1], &[2, 3]).unwrap_err().to_string();
        assert!(
            message.contains("upgrade the board's software"),
            "{message}"
        );
    }

    #[test]
    fn a_gap_names_both_sides() {
        let message = negotiate(&[2], &[1, 3]).unwrap_err().to_string();
        assert!(message.contains("matrixctl or the board"), "{message}");
    }
}
