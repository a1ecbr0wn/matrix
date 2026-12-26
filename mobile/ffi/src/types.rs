//! The values that cross to Swift and Kotlin. Those marked `remote` are `matrix-core`'s own, repeated here because
//! UniFFI has to see their fields; the compiler refuses a copy that does not match.

pub use matrix_core::client::{Connections, LogLine, LogPage, Status, UpdateStatus};
pub use matrix_core::error::{ApiError, Older, Saved};

use matrix_core::{apps, log, update};

use crate::error::BoardError;

#[uniffi::remote(Record)]
pub struct ApiError {
    pub path: String,
    pub message: String,
}

#[uniffi::remote(Enum)]
pub enum Older {
    Board,
    Client,
    Unclear,
}

#[uniffi::remote(Enum)]
pub enum Saved {
    No,
    Yes,
    Unknown,
}

#[uniffi::remote(Record)]
pub struct Status {
    pub api_version: Option<u32>,
    pub circuitpython: Option<String>,
    pub uptime_s: Option<u64>,
    pub free_kb: Option<u64>,
    pub connections: Option<Connections>,
    pub current_app: Option<String>,
    pub config_state: Option<String>,
    pub config_error: Option<String>,
    pub update: Option<UpdateStatus>,
    pub boot: Option<String>,
}

#[uniffi::remote(Record)]
pub struct Connections {
    pub open: Option<u64>,
    pub peak: Option<u64>,
}

#[uniffi::remote(Record)]
pub struct UpdateStatus {
    pub state: Option<String>,
    pub version: Option<String>,
    pub latest: Option<String>,
    pub checked: Option<String>,
    pub result: Option<String>,
    pub ok: Option<bool>,
}

#[uniffi::remote(Record)]
pub struct LogLine {
    pub seq: u64,
    pub t: u64,
    pub text: String,
}

#[uniffi::remote(Record)]
pub struct LogPage {
    pub boot: String,
    pub next: u64,
    pub dropped: u64,
    pub lines: Vec<LogLine>,
}

/// One entry of the `app` list: where it is, from 0, its name if it has one, and its type.
#[derive(Debug, Clone, PartialEq, uniffi::Record)]
pub struct AppEntry {
    pub position: u32,
    pub name: Option<String>,
    pub kind: String,
}

impl From<apps::Entry> for AppEntry {
    /// `entry` with its position in a type that UniFFI has.
    fn from(entry: apps::Entry) -> Self {
        AppEntry {
            position: position(entry.position),
            name: entry.name,
            kind: entry.kind,
        }
    }
}

/// What one look at the log found.
#[derive(Debug, Clone, PartialEq, uniffi::Enum)]
pub enum LogEvent {
    /// The lines since the last look, maybe none, and how many were missed before them (`dropped`).
    Lines { page: LogPage },
    /// The board restarted, so its log began again. The next look reads the new log from its first line.
    Restarted,
    /// The board could not be reached, as when it is reloading. Looking again may find it.
    NoAnswer { reason: BoardError },
}

impl From<log::LogEvent> for LogEvent {
    /// `event` with names for the values it holds.
    fn from(event: log::LogEvent) -> Self {
        match event {
            log::LogEvent::Lines(page) => LogEvent::Lines { page },
            log::LogEvent::Restarted => LogEvent::Restarted,
            log::LogEvent::NoAnswer(error) => LogEvent::NoAnswer {
                reason: error.into(),
            },
        }
    }
}

/// What came of an update request that the board accepted.
#[derive(Debug, Clone, PartialEq, uniffi::Enum)]
pub enum UpdateOutcome {
    /// The board finished without a restart. Its own account says what it did and whether that went well.
    Finished { update: Option<UpdateStatus> },
    /// The board restarted and runs a different release: `previous` is the one before, if it named it.
    Updated {
        previous: Option<String>,
        update: Option<UpdateStatus>,
    },
    /// The board restarted, but runs the release it ran before, or names none.
    NotUpdated { update: Option<UpdateStatus> },
    /// The board did not say in time: the error of the last look, or none if it answered that one.
    NoAnswer { last: Option<BoardError> },
}

impl From<update::Outcome> for UpdateOutcome {
    /// `outcome` with names for the values it holds.
    fn from(outcome: update::Outcome) -> Self {
        match outcome {
            update::Outcome::Finished(update) => UpdateOutcome::Finished { update },
            update::Outcome::Updated { previous, update } => {
                UpdateOutcome::Updated { previous, update }
            }
            update::Outcome::NotUpdated(update) => UpdateOutcome::NotUpdated { update },
            update::Outcome::NoAnswer(last) => UpdateOutcome::NoAnswer {
                last: last.map(BoardError::from),
            },
        }
    }
}

/// `index`, a position or a count, as the `u32` it is outside Rust. No list or text is long enough for it not to fit.
pub(crate) fn position(index: usize) -> u32 {
    u32::try_from(index).unwrap_or(u32::MAX)
}
