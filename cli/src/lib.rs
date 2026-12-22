//! matrixctl: administer a Matrix display over its control API.

pub mod app_cmds;
pub mod background_job;
pub mod claude_usage;
pub mod cli;
pub mod cli_update;
pub mod client;
pub mod config_edit;
pub mod discover;
pub mod log_follow;
pub mod output;
pub mod path;
pub mod release_notice;
pub mod settings;
pub mod update_cmds;
pub mod versions;

#[cfg(test)]
pub(crate) mod testing;
