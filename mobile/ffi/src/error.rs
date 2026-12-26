//! `matrix-core`'s errors in a form UniFFI can carry: every value has a name, and none is called `message`, which
//! Kotlin's exceptions already have. The apps match on the type and write their own words.

use std::fmt;

use matrix_core::error::{AppError, Error, PathError};

use crate::types::{ApiError, Older, Saved, position};

/// A failed call to the board, or a change that cannot be made to a draft.
#[derive(Debug, Clone, PartialEq, uniffi::Error)]
pub enum BoardError {
    /// The board could not be reached.
    Network { detail: String },
    /// The board refused the token.
    Unauthorized,
    /// Any other unexpected answer.
    Http { status: u16, detail: String },
    /// The call was cancelled. `sent` says whether the board had already been sent the request that changes something,
    /// which cancelling does not take back.
    Cancelled { sent: bool },
    /// The configuration on the board is no longer the one the draft was loaded from, so nothing was sent.
    Changed,
    /// The configuration was rejected.
    Invalid { problems: Vec<ApiError> },
    /// The board cannot save now, and says why, such as a read-only flash.
    ReadOnly { reason: String },
    /// The board will not update, and says why.
    UpdateRefused { reason: String },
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
    /// A request was to use an HTTP method that is not sent.
    UnsupportedMethod { method: String },
    /// The board came back running its fallback configuration, and why if it says.
    Fallback { reason: Option<String> },
    /// The board did not answer again in time; the last error seen while waiting, if any, in words.
    Timeout { last: Option<String> },
    /// Saved, but the board gave no boot id before the save, so a reload cannot be told from no reload.
    Unconfirmed,
    /// The board took a reload or reboot, but gave no boot id before it, so its return cannot be told from no restart.
    RestartUnconfirmed,
    /// Saved, but the board then refused the token.
    SavedTokenRejected,
    /// A path is not well formed, or leads to nothing in the configuration.
    Path { problem: PathProblem },
    /// The `app` list cannot be read, or cannot be changed as asked.
    Apps { problem: AppProblem },
    /// A value given as JSON text is not JSON. `line` and `column` say where, from 1; `column` is 0 when the
    /// text ends at the start of a line, as empty text does.
    NotJson { line: u32, column: u32 },
}

/// A failed save: what went wrong, and whether the board has the configuration all the same.
#[derive(Debug, Clone, PartialEq, uniffi::Error)]
pub enum SaveError {
    Failed { reason: BoardError, saved: Saved },
}

/// What is wrong with a path. `at` is the path walked so far, empty at the top level.
#[derive(Debug, Clone, PartialEq, uniffi::Enum)]
pub enum PathProblem {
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
#[derive(Debug, Clone, PartialEq, uniffi::Enum)]
pub enum AppProblem {
    /// The configuration still uses the list's old name, `cycle`.
    StillCycle,
    /// There is no `app` list.
    NoList,
    /// `app` is there but is not a list.
    NotAList,
    /// The configuration is not a JSON object.
    NotAnObject,
    /// No app has this name.
    NotFound { name: String },
    /// Another app has this name already.
    Duplicate { name: String },
    /// An app, or the fields of a new one, is not a JSON object.
    EntryNotAnObject,
    /// `type` or `name` was given among the other fields of a new app.
    ReservedField { field: String },
    /// An app was to be moved after itself.
    AfterItself,
    /// There is no app at this position; `count` is the number of entries.
    NoPosition { position: u32, count: u32 },
}

impl From<Error> for BoardError {
    /// `error` with names for the values it holds.
    fn from(error: Error) -> Self {
        match error {
            Error::Network(detail) => BoardError::Network { detail },
            Error::Unauthorized => BoardError::Unauthorized,
            Error::Http { status, message } => BoardError::Http {
                status,
                detail: message,
            },
            Error::Cancelled { sent } => BoardError::Cancelled { sent },
            Error::Changed => BoardError::Changed,
            Error::Invalid(problems) => BoardError::Invalid { problems },
            Error::ReadOnly(reason) => BoardError::ReadOnly { reason },
            Error::UpdateRefused(reason) => BoardError::UpdateRefused { reason },
            Error::Unversioned => BoardError::Unversioned,
            Error::Incompatible {
                board,
                client,
                older,
            } => BoardError::Incompatible {
                board,
                client,
                older,
            },
            Error::NoClaudeUsage => BoardError::NoClaudeUsage,
            Error::BadResponse => BoardError::BadResponse,
            Error::UnsupportedMethod(method) => BoardError::UnsupportedMethod { method },
            Error::Fallback(reason) => BoardError::Fallback { reason },
            Error::Timeout(last) => BoardError::Timeout {
                last: last.map(|error| error.to_string()),
            },
            Error::Unconfirmed => BoardError::Unconfirmed,
            Error::RestartUnconfirmed => BoardError::RestartUnconfirmed,
            Error::SavedTokenRejected => BoardError::SavedTokenRejected,
            Error::Path(error) => BoardError::Path {
                problem: error.into(),
            },
            Error::Apps(error) => BoardError::Apps {
                problem: error.into(),
            },
        }
    }
}

impl From<matrix_core::SaveError> for SaveError {
    /// `error` with its reason converted.
    fn from(error: matrix_core::SaveError) -> Self {
        SaveError::Failed {
            reason: error.error.into(),
            saved: error.saved,
        }
    }
}

impl From<serde_json::Error> for BoardError {
    /// Where `error` is in the text, and nothing of the text itself, which may hold a secret.
    fn from(error: serde_json::Error) -> Self {
        BoardError::NotJson {
            line: position(error.line()),
            column: position(error.column()),
        }
    }
}

impl From<PathError> for PathProblem {
    /// The same problem.
    fn from(error: PathError) -> Self {
        match error {
            PathError::UnterminatedQuote { path } => PathProblem::UnterminatedQuote { path },
            PathError::ExpectedDot { path } => PathProblem::ExpectedDot { path },
            PathError::EmptySegment { path } => PathProblem::EmptySegment { path },
            PathError::Empty => PathProblem::Empty,
            PathError::NoKey { key, at } => PathProblem::NoKey { key, at },
            PathError::Unnamed { at } => PathProblem::Unnamed { at },
            PathError::Position { position, at } => PathProblem::Position { position, at },
            PathError::NoEntry { name, at } => PathProblem::NoEntry { name, at },
            PathError::SingleValue { key, at } => PathProblem::SingleValue { key, at },
        }
    }
}

impl From<AppError> for AppProblem {
    /// The same problem, with positions in a type that UniFFI has.
    fn from(error: AppError) -> Self {
        match error {
            AppError::StillCycle => AppProblem::StillCycle,
            AppError::NoList => AppProblem::NoList,
            AppError::NotAList => AppProblem::NotAList,
            AppError::NotAnObject => AppProblem::NotAnObject,
            AppError::NotFound(name) => AppProblem::NotFound { name },
            AppError::Duplicate(name) => AppProblem::Duplicate { name },
            AppError::EntryNotAnObject => AppProblem::EntryNotAnObject,
            AppError::ReservedField(field) => AppProblem::ReservedField { field },
            AppError::AfterItself => AppProblem::AfterItself,
            AppError::NoPosition {
                position: at,
                count,
            } => AppProblem::NoPosition {
                position: position(at),
                count: position(count),
            },
        }
    }
}

impl fmt::Display for BoardError {
    /// Write the kind of failure and its values, for a developer's log; the apps have their own words for people.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{self:?}")
    }
}

impl std::error::Error for BoardError {}

impl fmt::Display for SaveError {
    /// Write the reason and whether the configuration was saved, for a developer's log.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let SaveError::Failed { reason, saved } = self;
        write!(f, "{reason} (saved: {saved:?})")
    }
}

impl std::error::Error for SaveError {
    /// The failure behind this one.
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        let SaveError::Failed { reason, .. } = self;
        Some(reason)
    }
}
