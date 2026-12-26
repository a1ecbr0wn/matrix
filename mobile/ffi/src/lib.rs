//! `matrix-core` for Swift and Kotlin. Nothing is decided here: each call is passed on, and its values are turned into
//! types that UniFFI can carry.
//!
//! Every call that talks to the board blocks, so an app makes it off its main thread.

mod board;
mod draft;
mod error;
mod types;

pub use board::{BoardClient, CancelToken, LogFollower, LogStart};
pub use draft::ConfigDraft;
pub use error::{AppProblem, BoardError, PathProblem, SaveError};
pub use types::*;

uniffi::setup_scaffolding!();
