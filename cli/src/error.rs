//! What a command fails with, and the message printed for it.

use std::fmt;

use matrix_core::error::{AppError, Older, PathError};

/// A failed command. `Display` gives the message shown to the user.
#[derive(Debug)]
pub enum Error {
    /// The board, or the library that talks to it, could not do what was asked.
    Board(matrix_core::Error),
    /// A mistake in the command, the settings or a file.
    User(String),
}

impl From<matrix_core::Error> for Error {
    /// `error` as the failure of a command.
    fn from(error: matrix_core::Error) -> Self {
        Error::Board(error)
    }
}

impl From<matrix_core::SaveError> for Error {
    /// `failure` as the failure of a command. Only the error is kept, so whether the board may have the
    /// configuration is said only where the error's own message says it.
    fn from(failure: matrix_core::SaveError) -> Self {
        Error::Board(failure.error)
    }
}

impl fmt::Display for Error {
    /// Write the message: the library's own, unless this tool has a command to name or its own way to say it.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        use matrix_core::Error as Core;
        match self {
            Error::User(message) => write!(f, "{message}"),
            Error::Board(Core::Incompatible {
                board,
                client,
                older,
            }) => {
                let advice = match older {
                    Older::Client => "upgrade matrixctl",
                    Older::Board => "upgrade the board's software",
                    Older::Unclear => "upgrade matrixctl or the board's software",
                };
                write!(
                    f,
                    "the board serves API versions {board:?} and matrixctl speaks {client:?}: {advice}"
                )
            }
            Error::Board(error @ Core::Path(PathError::Unnamed { .. })) => {
                write!(f, "{error}; use `matrixctl config edit`")
            }
            Error::Board(error @ Core::Apps(AppError::StillCycle)) => {
                write!(f, "{error} with `matrixctl config edit`")
            }
            Error::Board(Core::Apps(AppError::ReservedField(key))) => {
                write!(f, "`{key}` is set by the command, not by a key=value pair")
            }
            Error::Board(error) => write!(f, "{error}"),
        }
    }
}

impl std::error::Error for Error {}

#[cfg(test)]
mod tests {
    use super::*;
    use matrix_core::versions::negotiate;

    /// The message for having no API version in common.
    fn incompatible(board: &[u32], tool: &[u32]) -> String {
        Error::from(negotiate(board, tool).unwrap_err()).to_string()
    }

    #[test]
    fn no_version_in_common_says_which_side_to_upgrade() {
        assert_eq!(
            incompatible(&[2, 3], &[1]),
            "the board serves API versions [2, 3] and matrixctl speaks [1]: upgrade matrixctl"
        );
        assert_eq!(
            incompatible(&[1], &[2, 3]),
            "the board serves API versions [1] and matrixctl speaks [2, 3]: upgrade the board's software"
        );
        assert_eq!(
            incompatible(&[2], &[1, 3]),
            "the board serves API versions [2] and matrixctl speaks [1, 3]: upgrade matrixctl or the board's software"
        );
    }

    #[test]
    fn a_problem_that_a_command_solves_names_the_command() {
        let message = |error: matrix_core::Error| Error::from(error).to_string();
        assert_eq!(
            message(PathError::Unnamed { at: "app".into() }.into()),
            "the members of `app` have no name, so they cannot be addressed; use `matrixctl config edit`"
        );
        assert_eq!(
            message(AppError::StillCycle.into()),
            "the configuration still calls the list `cycle`; rename it to `app` with `matrixctl config edit`"
        );
        assert_eq!(
            message(AppError::ReservedField("type".into()).into()),
            "`type` is set by the command, not by a key=value pair"
        );
    }

    #[test]
    fn any_other_failure_has_the_librarys_words() {
        assert_eq!(
            Error::from(matrix_core::Error::Unauthorized).to_string(),
            "the board refused the token"
        );
    }
}
