//! The library that talks to a Matrix display over its control API, shared by `matrixctl` and the mobile apps.

pub mod apps;
pub mod cancel;
pub mod client;
pub mod error;
pub mod log;
pub mod path;
pub mod release;
pub mod restart;
pub mod save;
pub mod update;
pub mod versions;

#[cfg(any(test, feature = "testing"))]
pub mod testing;

pub use error::{Error, SaveError};
