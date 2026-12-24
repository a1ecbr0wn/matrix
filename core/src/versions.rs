//! Choosing the API version both sides speak.

use crate::error::{Error, Older};

/// The API versions this library speaks.
pub const SUPPORTED: &[u32] = &[1];

/// The highest version in both `board`, the versions the board serves, and `client`, those spoken here; or
/// `Incompatible`, which says which side is older.
pub fn negotiate(board: &[u32], client: &[u32]) -> Result<u32, Error> {
    if let Some(common) = board.iter().filter(|v| client.contains(v)).max() {
        return Ok(*common);
    }
    let older = match (board.iter().min(), board.iter().max()) {
        (Some(min), _) if Some(min) > client.iter().max() => Older::Client,
        (_, Some(max)) if Some(max) < client.iter().min() => Older::Board,
        (None, _) | (_, None) => Older::Board,
        _ => Older::Unclear,
    };
    Err(Error::Incompatible {
        board: board.to_vec(),
        client: client.to_vec(),
        older,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The error for a `board` and a `client` with nothing in common, when `older` is the older side.
    fn incompatible(board: &[u32], client: &[u32], older: Older) -> Result<u32, Error> {
        Err(Error::Incompatible {
            board: board.to_vec(),
            client: client.to_vec(),
            older,
        })
    }

    #[test]
    fn highest_common_version_wins() {
        assert_eq!(negotiate(&[1, 2, 3], &[2, 3, 4]), Ok(3));
        assert_eq!(negotiate(&[1], &[1]), Ok(1));
    }

    #[test]
    fn a_newer_board_means_the_client_is_older() {
        assert_eq!(
            negotiate(&[2, 3], &[1]),
            incompatible(&[2, 3], &[1], Older::Client)
        );
    }

    #[test]
    fn an_older_board_or_one_that_serves_nothing_means_the_board_is_older() {
        assert_eq!(
            negotiate(&[1], &[2, 3]),
            incompatible(&[1], &[2, 3], Older::Board)
        );
        assert_eq!(negotiate(&[], &[1]), incompatible(&[], &[1], Older::Board));
    }

    #[test]
    fn a_gap_does_not_say_which_side_is_older() {
        assert_eq!(
            negotiate(&[2], &[1, 3]),
            incompatible(&[2], &[1, 3], Older::Unclear)
        );
    }
}
