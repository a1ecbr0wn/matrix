//! What can go wrong, as facts a caller can match on. `Display` gives plain wording that suits any caller; one that
//! knows more, such as the command that would help, writes its own.

use std::fmt;

use serde::{Deserialize, Serialize};

/// One problem the board found in a configuration.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize)]
pub struct ApiError {
    pub path: String,
    pub message: String,
}

/// Which side is too old when the board and this library have no API version in common.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Older {
    /// The board's software.
    Board,
    /// This library, and so the program that uses it.
    Client,
    /// It cannot be told: the versions of each side lie on both sides of the other's.
    Unclear,
}

/// A failed call to the board, or a change that cannot be made to a configuration.
#[derive(Debug, Clone, PartialEq)]
pub enum Error {
    /// The board could not be reached.
    Network(String),
    /// The board refused the token.
    Unauthorized,
    /// Any other unexpected answer.
    Http { status: u16, message: String },
    /// The call was cancelled. `sent` says whether the board had already been sent the request that changes something,
    /// which cancelling does not take back.
    Cancelled { sent: bool },
    /// The configuration on the board is no longer the one that was loaded, so nothing was sent.
    Changed,
    /// The configuration was rejected (422).
    Invalid(Vec<ApiError>),
    /// The board cannot save now (409). The string is the board's own reason, such as a read-only flash.
    ReadOnly(String),
    /// The board will not update, and says why (409): updating is off, the flash is a computer's, or a release is
    /// waiting to confirm itself.
    UpdateRefused(String),
    /// The board's software is from before the API had versions.
    Unversioned,
    /// No API version in common: the versions the board serves, those this library speaks, and which side is older.
    Incompatible {
        board: Vec<u32>,
        client: Vec<u32>,
        older: Older,
    },
    /// The board's software is from before it could show Claude usage.
    NoClaudeUsage,
    /// The board's answer could not be read.
    BadResponse,
    /// A transport was asked for an HTTP method it does not send.
    UnsupportedMethod(String),
    /// The board came back running its fallback configuration, and why if it says.
    Fallback(Option<String>),
    /// The board did not answer again in time; the last error seen while waiting, if any.
    Timeout(Option<Box<Error>>),
    /// Saved, but the board gave no boot id before the save, so a reload cannot be told from no reload.
    Unconfirmed,
    /// The board took a reload or reboot, but gave no boot id before it, so its return cannot be told from no restart.
    RestartUnconfirmed,
    /// Saved, but the board then refused the token.
    SavedTokenRejected,
    /// A path is not well formed, or leads to nothing in the configuration.
    Path(PathError),
    /// The `app` list cannot be read, or cannot be changed as asked.
    Apps(AppError),
}

/// Whether a configuration that was to be saved is on the board.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Saved {
    /// It is not: it was never sent, or the board refused it.
    No,
    /// It is, though something went wrong after that.
    Yes,
    /// It may be: the board's answer was lost, or was a failure of its own. A restart seen after that proves nothing.
    Unknown,
}

/// A failed save: what went wrong, and whether the board has the configuration all the same.
#[derive(Debug, Clone, PartialEq)]
pub struct SaveError {
    pub error: Error,
    pub saved: Saved,
}

impl SaveError {
    /// `error`, from before the configuration was sent.
    pub(crate) fn not_saved(error: Error) -> Self {
        SaveError {
            error,
            saved: Saved::No,
        }
    }
}

/// What is wrong with a path. `at` is the path walked so far, empty at the top level.
#[derive(Debug, Clone, PartialEq)]
pub enum PathError {
    /// A quote is not closed in `path`.
    UnterminatedQuote { path: String },
    /// Something other than a `.` follows a quoted segment in `path`.
    ExpectedDot { path: String },
    /// Two dots together in `path`, or one at either end, or no text at all.
    EmptySegment { path: String },
    /// No segments were given.
    Empty,
    /// The object at `at` has no such key.
    NoKey { key: String, at: String },
    /// The members of the list at `at` have no names to address them by.
    Unnamed { at: String },
    /// A list member was addressed by its position; members are addressed by name.
    Position { position: String, at: String },
    /// The list at `at` has no member of that name.
    NoEntry { name: String, at: String },
    /// The value at `at` is neither an object nor a list, so nothing is inside it.
    SingleValue { key: String, at: String },
}

/// What is wrong with the `app` list, or with a change to it.
#[derive(Debug, Clone, PartialEq)]
pub enum AppError {
    /// The configuration still uses the list's old name, `cycle`.
    StillCycle,
    /// There is no `app` list.
    NoList,
    /// `app` is there but is not a list.
    NotAList,
    /// The configuration is not a JSON object.
    NotAnObject,
    /// No app has this name.
    NotFound(String),
    /// Another app has this name already.
    Duplicate(String),
    /// A new version of an app is not a JSON object.
    EntryNotAnObject,
    /// `type` or `name` was given among the other fields of a new app.
    ReservedField(String),
    /// An app was to be moved after itself.
    AfterItself,
    /// There is no app at this position; `count` is the number of entries.
    NoPosition { position: usize, count: usize },
}

impl From<PathError> for Error {
    /// `error` as a failure of the library.
    fn from(error: PathError) -> Self {
        Error::Path(error)
    }
}

impl From<AppError> for Error {
    /// `error` as a failure of the library.
    fn from(error: AppError) -> Self {
        Error::Apps(error)
    }
}

impl fmt::Display for Older {
    /// Write what to upgrade.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Older::Board => "upgrade the board's software",
            Older::Client => "upgrade this program",
            Older::Unclear => "upgrade this program or the board's software",
        })
    }
}

impl fmt::Display for Error {
    /// Write the failure in words.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Error::Network(e) => write!(f, "cannot reach the board: {e}"),
            Error::Unauthorized => write!(f, "the board refused the token"),
            Error::Http { status, message } => write!(f, "the board answered {status}: {message}"),
            Error::Cancelled { sent: false } => write!(f, "cancelled before anything was sent"),
            Error::Cancelled { sent: true } => write!(
                f,
                "cancelled while waiting for the board, which had already been sent the request"
            ),
            Error::Changed => write!(
                f,
                "the configuration on the board has changed since it was loaded, nothing was saved"
            ),
            Error::Invalid(errors) => {
                let lines: Vec<String> = errors
                    .iter()
                    .map(|e| format!("{}: {}", e.path, e.message))
                    .collect();
                write!(
                    f,
                    "the configuration was rejected, nothing was changed:\n{}",
                    lines.join("\n")
                )
            }
            Error::ReadOnly(why) => {
                write!(f, "the board cannot save now, nothing was changed: {why}")
            }
            Error::UpdateRefused(why) => write!(f, "the board will not update: {why}"),
            Error::Unversioned => write!(
                f,
                "this board has no versioned API; upgrade the board's software"
            ),
            Error::Incompatible {
                board,
                client,
                older,
            } => write!(
                f,
                "the board serves API versions {board:?} and this program speaks {client:?}: {older}"
            ),
            Error::NoClaudeUsage => write!(
                f,
                "this board's software cannot show Claude usage; upgrade it"
            ),
            Error::BadResponse => write!(f, "the board's answer was not what was expected"),
            Error::UnsupportedMethod(method) => write!(f, "unsupported method {method}"),
            Error::Fallback(why) => write!(
                f,
                "the board is running its fallback configuration: {}",
                match why {
                    Some(why) => why.as_str(),
                    None => "no reason given",
                }
            ),
            Error::Timeout(last) => {
                write!(f, "the board did not answer again within 30 seconds")?;
                match last {
                    Some(last) => write!(f, " (last error: {last})"),
                    None => write!(f, " (it kept answering from the same boot)"),
                }
            }
            Error::Unconfirmed => write!(
                f,
                "the configuration was saved, but the reload could not be confirmed: the board did not report a boot id before the save"
            ),
            Error::RestartUnconfirmed => write!(
                f,
                "the board took the request, but its restart could not be confirmed: it did not report a boot id before"
            ),
            Error::SavedTokenRejected => write!(
                f,
                "the configuration was saved, but the board no longer accepts this token (did you change control_api.token?)"
            ),
            Error::Path(error) => write!(f, "{error}"),
            Error::Apps(error) => write!(f, "{error}"),
        }
    }
}

/// How a message names the list at `at`: its path, or the top level when that is empty.
fn place(at: &str) -> &str {
    if at.is_empty() { "the top level" } else { at }
}

impl fmt::Display for SaveError {
    /// Write what went wrong, in the words of the error itself.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.error)
    }
}

impl fmt::Display for PathError {
    /// Write the problem in words.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            PathError::UnterminatedQuote { path } => {
                write!(f, "unterminated quote in path `{path}`")
            }
            PathError::ExpectedDot { path } => {
                write!(f, "expected `.` after a quoted segment in `{path}`")
            }
            PathError::EmptySegment { path } => write!(f, "empty segment in path `{path}`"),
            PathError::Empty => write!(f, "empty path"),
            PathError::NoKey { key, at } => write!(f, "no key `{key}` at `{at}`"),
            PathError::Unnamed { at } => write!(
                f,
                "the members of `{}` have no name, so they cannot be addressed",
                place(at)
            ),
            PathError::Position { position, at } => write!(
                f,
                "`{position}` is a position; address the members of `{}` by their name instead",
                place(at)
            ),
            PathError::NoEntry { name, at } => {
                write!(f, "`{}` has no entry named `{name}`", place(at))
            }
            PathError::SingleValue { key, at } => {
                write!(f, "`{at}` is a single value, it has no `{key}`")
            }
        }
    }
}

impl fmt::Display for AppError {
    /// Write the problem in words.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            AppError::StillCycle => write!(
                f,
                "the configuration still calls the list `cycle`; rename it to `app`"
            ),
            AppError::NoList => write!(f, "the configuration has no `app` list"),
            AppError::NotAList => write!(f, "`app` is not a list"),
            AppError::NotAnObject => write!(f, "the configuration is not an object"),
            AppError::NotFound(name) => write!(f, "no app is named `{name}`"),
            AppError::Duplicate(name) => write!(f, "an app is already named `{name}`"),
            AppError::EntryNotAnObject => write!(f, "an app must be an object"),
            AppError::ReservedField(key) => {
                write!(f, "`{key}` is set on its own, not among the other fields")
            }
            AppError::AfterItself => write!(f, "an app cannot be moved after itself"),
            AppError::NoPosition { position, count } => write!(
                f,
                "there is no app at position {position} ({count} entries)"
            ),
        }
    }
}

impl std::error::Error for Error {}
impl std::error::Error for SaveError {}
impl std::error::Error for PathError {}
impl std::error::Error for AppError {}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_refused_update_is_reported_in_words() {
        assert_eq!(
            Error::UpdateRefused("updating is switched off".into()).to_string(),
            "the board will not update: updating is switched off"
        );
    }

    #[test]
    fn a_rejected_configuration_lists_each_problem() {
        let problem = |path: &str, message: &str| ApiError {
            path: path.into(),
            message: message.into(),
        };
        assert_eq!(
            Error::Invalid(vec![problem("a.b", "bad"), problem("c", "worse")]).to_string(),
            "the configuration was rejected, nothing was changed:\na.b: bad\nc: worse"
        );
    }

    #[test]
    fn a_timeout_says_what_was_seen_last() {
        assert_eq!(
            Error::Timeout(Some(Box::new(Error::Network("refused".into())))).to_string(),
            "the board did not answer again within 30 seconds (last error: cannot reach the board: refused)"
        );
        assert_eq!(
            Error::Timeout(None).to_string(),
            "the board did not answer again within 30 seconds (it kept answering from the same boot)"
        );
    }

    #[test]
    fn no_message_names_the_command_line_tool() {
        let at = || "app".to_string();
        let errors: Vec<Error> = vec![
            Error::Unversioned,
            Error::Incompatible {
                board: vec![2],
                client: vec![1],
                older: Older::Client,
            },
            Error::Incompatible {
                board: vec![2],
                client: vec![1, 3],
                older: Older::Unclear,
            },
            Error::NoClaudeUsage,
            Error::BadResponse,
            Error::Cancelled { sent: false },
            Error::Cancelled { sent: true },
            Error::Changed,
            Error::Unconfirmed,
            Error::RestartUnconfirmed,
            Error::SavedTokenRejected,
            PathError::Unnamed { at: at() }.into(),
            PathError::Position {
                position: "1".into(),
                at: at(),
            }
            .into(),
            AppError::StillCycle.into(),
            AppError::ReservedField("type".into()).into(),
        ];
        for error in errors {
            assert!(!error.to_string().contains("matrixctl"), "{error}");
        }
    }

    #[test]
    fn a_list_with_no_path_is_called_the_top_level() {
        assert_eq!(
            PathError::Unnamed { at: String::new() }.to_string(),
            "the members of `the top level` have no name, so they cannot be addressed"
        );
    }
}
