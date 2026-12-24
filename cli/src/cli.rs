//! The command line: arguments, the dependencies that touch the world, and `run`.

use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::Command as Process;
use std::sync::Arc;
use std::time::Duration;

use clap::{Parser, Subcommand};
use matrix_core::SaveError;
use matrix_core::client::{Api, Transport, UpdateAction, UreqTransport, sanitize};
use matrix_core::save::{self, Applied, Sleeper, ThreadSleeper};
use matrix_core::{apps, path};
use serde_json::Value;

use crate::background_job::{self, Job, Jobs, RunFn, System};
use crate::cli_update::{self, GithubInstaller, Installer};
use crate::config_edit::{self, Editor, EnvEditor};
use crate::discover::{self, Board};
use crate::error::Error;
use crate::path::parse_value;
use crate::{claude_usage, log_follow, output, release_notice, settings, update_cmds};

#[derive(Parser)]
#[command(name = "matrixctl", version, about = "Administer a Matrix display")]
pub struct Cli {
    /// The board's URL, such as http://matrix-display.local:5000
    #[arg(long, global = true)]
    url: Option<String>,
    /// Print JSON instead of text
    #[arg(long, global = true)]
    json: bool,
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Show the state of the board
    Status,
    /// Reload the board
    Reload,
    /// Reboot the board: a full reset that runs boot.py again, which a reload does not
    Reboot,
    /// Show or change the configuration
    #[command(subcommand)]
    Config(ConfigCmd),
    /// Show or change the apps in the configuration
    #[command(subcommand)]
    App(AppCmd),
    /// Show or follow the log
    #[command(subcommand)]
    Log(LogCmd),
    /// Check for, or install, a new release of the board's software
    #[command(subcommand)]
    Update(UpdateCmd),
    /// Send how much of the Claude limits is used to the board, once
    ClaudeUsage {
        /// The Claude Code program, when it is not the `claude` on the PATH
        #[arg(long, global = true, value_name = "PATH")]
        claude: Option<String>,
        #[command(subcommand)]
        job: Option<JobCmd>,
    },
    /// Show the version of this tool and of the software on the board
    Version,
    /// List the boards on the local network
    Discover,
}

#[derive(Subcommand)]
enum JobCmd {
    /// Install a background job that sends it every five minutes
    Install,
    /// Stop and remove the background job
    Remove,
}

#[derive(Subcommand)]
enum UpdateCmd {
    /// Look for a newer release and say what was found; nothing is installed
    Check,
    /// Install the latest release now, whatever the time of day, and restart the board
    Apply,
    /// Update this tool from the GitHub releases: to the latest release, or to the release named, such as v0.5.0
    Cli {
        /// The release to install, newer or older than this one, such as v0.5.0
        version: Option<String>,
    },
}

#[derive(Subcommand)]
enum ConfigCmd {
    /// Print the configuration (secrets are masked)
    Show,
    /// Print the value at a path
    Get { path: String },
    /// Set the value at a path
    Set {
        path: String,
        value: String,
        /// Treat the value as a string even when it is valid JSON
        #[arg(long)]
        string: bool,
    },
    /// Edit the configuration in $VISUAL or $EDITOR
    Edit,
    /// Write the configuration to a file, or to stdout
    Pull { file: Option<PathBuf> },
    /// Replace the configuration with a file
    Push { file: PathBuf },
    /// Check a file against the board without saving it
    Validate { file: PathBuf },
}

#[derive(Subcommand)]
enum AppCmd {
    /// List the apps
    List,
    /// Add an app at the end of the list
    Add {
        #[arg(value_name = "TYPE")]
        kind: String,
        #[arg(long)]
        name: String,
        /// Settings of the app, as key=value; values are read as JSON when they are valid JSON
        pairs: Vec<String>,
        /// Treat every value as a string, even when it is valid JSON
        #[arg(long)]
        string: bool,
    },
    /// Remove an app
    Remove { name: String },
    /// Move an app to just after another
    Move {
        name: String,
        #[arg(long)]
        after: String,
    },
    /// Give an unnamed app a name, by its position in `app list` (from 0)
    Name { position: usize, name: String },
}

#[derive(Subcommand)]
enum LogCmd {
    /// Print the most recent lines
    Show {
        #[arg(short, default_value_t = 100, value_parser = clap::value_parser!(u64).range(1..))]
        n: u64,
    },
    /// Print the most recent lines, then new ones as they come
    Follow {
        #[arg(short, default_value_t = 50, value_parser = clap::value_parser!(u64).range(1..))]
        n: u64,
    },
}

/// Reads an environment variable by name; `None` when it is not set.
pub type EnvFn = Box<dyn Fn(&str) -> Option<String>>;
/// Runs a shell command, for no longer than the limit when there is one, and returns its output text, or why it failed.
pub type ShellFn = Box<dyn Fn(&str, Option<Duration>) -> Result<String, String>>;
/// Asks the program given and returns its answer, or why there is none.
pub type CommandFn = Box<dyn Fn(&str) -> Result<String, String>>;

/// What the tool takes from the world, so that tests can replace it: the environment, the settings file, shell
/// commands, sleeping, the editor, mDNS browsing, the Ctrl-C flag (`keep_going`), releases of this tool, Claude Code and
/// what the background job is installed with.
pub struct Deps {
    pub env: EnvFn,
    /// The text of the settings file: none when there is no file, an error when it cannot be read.
    pub settings_file: Result<Option<String>, String>,
    /// Runs a shell command (`token_cmd`) and returns its output text, or why it failed.
    pub run_command: ShellFn,
    pub sleeper: Box<dyn Sleeper>,
    pub editor: Box<dyn Editor>,
    pub browse: Box<dyn Fn() -> Vec<Board>>,
    pub keep_going: Box<dyn Fn() -> bool>,
    /// Finds releases of this tool and replaces it with one, for `update cli`.
    pub installer: Box<dyn Installer>,
    /// Asks the Claude Code program given for `/usage` and returns its answer, or why there is none.
    pub ask_claude: CommandFn,
    /// What starts background jobs on this computer; none where they are not supported.
    pub job_system: Option<System>,
    /// The path of this tool, for the background job to run.
    pub this_program: Result<PathBuf, String>,
    /// Runs a program without a shell, to install and remove the background job.
    pub run_program: RunFn,
}

impl Deps {
    /// The dependencies for the real world: the settings file under the home directory, the platform's shell for
    /// `token_cmd`, the real editor and sleeper, and mDNS browsing.
    pub fn real() -> Self {
        let env = |name: &str| std::env::var(name).ok();
        let settings_file = match settings::home_dir(cfg!(windows), &env) {
            Some(home) => {
                let file = settings::file_path(&home);
                match std::fs::read_to_string(&file) {
                    Ok(text) => Ok(Some(text)),
                    Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
                    Err(e) => Err(format!("cannot read the settings file {file}: {e}")),
                }
            }
            None => Ok(None),
        };
        Deps {
            env: Box::new(env),
            settings_file,
            run_command: Box::new(|command, limit| {
                if let Some(limit) = limit {
                    let output = claude_usage::output_within(shell_process(command), limit)?;
                    return if output.status.success() {
                        Ok(output.text)
                    } else {
                        Err(format!("it exited with {}", output.status))
                    };
                }
                let output = shell_process(command).output().map_err(|e| e.to_string())?;
                if output.status.success() {
                    String::from_utf8(output.stdout)
                        .map_err(|_| "its output is not text".to_string())
                } else {
                    Err(format!("it exited with {}", output.status))
                }
            }),
            sleeper: Box::new(ThreadSleeper::new()),
            editor: Box::new(EnvEditor),
            browse: Box::new(|| discover::browse(discover::BROWSE_TIME)),
            keep_going: Box::new(|| true),
            installer: Box::new(GithubInstaller::new(None, None)),
            ask_claude: Box::new(claude_usage::ask),
            job_system: System::here(),
            this_program: std::env::current_exe().map_err(|e| e.to_string()),
            run_program: Box::new(run_program),
        }
    }
}

/// Run `[program, argument, ...]` and return its output text, or its error text when it fails.
fn run_program(command: &[&str]) -> Result<String, String> {
    let (program, arguments) = command.split_first().ok_or("no program given")?;
    let output = Process::new(program)
        .args(arguments)
        .output()
        .map_err(|e| e.to_string())?;
    if output.status.success() {
        Ok(String::from_utf8_lossy(&output.stdout).into_owned())
    } else {
        let why = sanitize(&String::from_utf8_lossy(&output.stderr));
        Err(if why.is_empty() {
            format!("it exited with {}", output.status)
        } else {
            why
        })
    }
}

/// A process that runs `command` through the platform's shell: `sh -c` on Unix, `cmd /C` on Windows. On Windows the
/// command goes to `cmd` as it is (`raw_arg`), since the usual argument quoting turns a `"` into `\"`, which `cmd`
/// does not understand.
fn shell_process(command: &str) -> Process {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let mut process = Process::new("cmd");
        process.arg("/C").raw_arg(command);
        process
    }
    #[cfg(not(windows))]
    {
        let mut process = Process::new("sh");
        process.arg("-c").arg(command);
        process
    }
}

/// Run the tool; the result is the exit code (0 on success). After the command's output or error, a note goes to `err`
/// when the board runs a newer release than this tool (see `release_notice::newer_board`).
pub fn run<I, S>(args: I, deps: &Deps, out: &mut dyn Write, err: &mut dyn Write) -> u8
where
    I: IntoIterator<Item = S>,
    S: Into<std::ffi::OsString> + Clone,
{
    let cli = match Cli::try_parse_from(args) {
        Ok(cli) => cli,
        Err(e) => {
            let _ = e.print();
            return if e.use_stderr() { 2 } else { 0 };
        }
    };
    let json = cli.json;
    let mut board_release = None;
    let code = match execute(&cli, deps, out, err, &mut board_release) {
        Ok(()) => 0,
        Err(e) => {
            let _ = output::error(err, &e, json);
            1
        }
    };
    // After the command's own output or error, on stderr so that stdout and `--json` are as they were.
    if let Some(note) = board_release
        .and_then(|board| release_notice::newer_board(env!("CARGO_PKG_VERSION"), &board))
    {
        let _ = writeln!(err, "{note}");
    }
    code
}

fn io_error(e: std::io::Error) -> Error {
    Error::User(format!("cannot write output: {e}"))
}

/// Run `update cli` for this build: install the latest release of this tool, or the release `version` names, in place
/// of this tool, through `deps.installer`. `version` is `None` for the latest, and `json` and `out` are as for
/// `cli_update::run`, whose result this returns.
fn update_this_tool(
    deps: &Deps,
    version: Option<&str>,
    json: bool,
    out: &mut dyn Write,
) -> Result<(), Error> {
    cli_update::run(
        &*deps.installer,
        env!("CARGO_PKG_VERSION"),
        version,
        json,
        out,
    )
}

/// Run `claude-usage install` or `claude-usage remove`. Neither contacts a board.
fn background_job(
    cli: &Cli,
    deps: &Deps,
    claude: Option<&str>,
    command: &JobCmd,
    out: &mut dyn Write,
) -> Result<(), Error> {
    let system = deps.job_system.ok_or_else(|| {
        Error::User("the background job can be installed on macOS and Linux only".into())
    })?;
    let home = settings::home_dir(cfg!(windows), &*deps.env)
        .ok_or_else(|| Error::User("cannot find your home directory: HOME is not set".into()))?;
    let jobs = Jobs {
        system,
        home: home.into(),
        config_home: (deps.env)("XDG_CONFIG_HOME").map(PathBuf::from),
        run: &*deps.run_program,
        sleeper: &*deps.sleeper,
    };
    let (text, value) = match command {
        JobCmd::Install => {
            let hint = jobs.install(&usage_job(cli, deps, claude)?)?;
            (
                format!("installed; it runs every five minutes, and {hint}"),
                serde_json::json!({"installed": true}),
            )
        }
        JobCmd::Remove => {
            let removed = jobs.remove()?;
            let text = if removed {
                "removed"
            } else {
                "there was no background job"
            };
            (text.to_string(), serde_json::json!({"removed": removed}))
        }
    };
    if cli.json {
        output::json_line(out, &value).map_err(io_error)
    } else {
        writeln!(out, "{text}").map_err(io_error)
    }
}

/// The job that runs `claude-usage` with this tool, the Claude Code found now and the board's URL when one is given.
///
/// The job does not see the shell's variables, so a token that is only in `MATRIXCTL_TOKEN` is an error here rather
/// than at every run; it is not copied, as the job's file is not the place for a secret.
fn usage_job(cli: &Cli, deps: &Deps, claude: Option<&str>) -> Result<Job, Error> {
    let file = deps
        .settings_file
        .as_ref()
        .map_err(|e| Error::User(e.clone()))?;
    let saved = settings::Settings::load(file.as_deref(), &|_| None)?;
    if saved.token.is_none_or(|t| t.is_empty()) && saved.token_cmd.is_none() {
        return Err(Error::User(
            "the background job needs `token` or `token_cmd` in the settings file; it does not see MATRIXCTL_TOKEN"
                .into(),
        ));
    }
    let search = (deps.env)("PATH").unwrap_or_default();
    let claude = find_program(claude.unwrap_or("claude"), &search)?;
    let this = deps
        .this_program
        .as_ref()
        .map_err(|e| Error::User(format!("cannot find the path of this tool: {e}")))?;
    let mut command = vec![background_job::text(this)?.to_string()];
    let url = cli.url.clone().or_else(|| (deps.env)("MATRIXCTL_URL"));
    if let Some(url) = url.filter(|u| !u.trim().is_empty()) {
        command.extend(["--url".to_string(), url.trim().to_string()]);
    }
    command.extend(["claude-usage", "--claude", background_job::text(&claude)?].map(String::from));
    Ok(Job {
        command,
        path: search,
    })
}

/// The full path of `program`: itself, from the current folder, when it is a path, or else the first file of that name
/// in the folders of `search`, a `PATH`. Links are kept, so a later update of the program is followed.
fn find_program(program: &str, search: &str) -> Result<PathBuf, Error> {
    let found = if Path::new(program).components().count() > 1 {
        Some(PathBuf::from(program)).filter(|p| p.is_file())
    } else {
        std::env::split_paths(search)
            .map(|folder| folder.join(program))
            .find(|p| p.is_file())
    };
    let found = found.ok_or_else(|| {
        Error::User(format!(
            "cannot find Claude Code ({}); name it with --claude <path>",
            sanitize(program)
        ))
    })?;
    std::path::absolute(&found)
        .map_err(|e| Error::User(format!("cannot find the path of {}: {e}", found.display())))
}

/// Run the command, connecting to the board first unless it is one that needs none: `discover`, `update cli`, and
/// `claude-usage install` and `remove`. `board_release` is set to the release named by the latest answer that
/// named one (a later answer without it does not clear it), whether or not the command succeeded.
fn execute(
    cli: &Cli,
    deps: &Deps,
    out: &mut dyn Write,
    err: &mut dyn Write,
    board_release: &mut Option<String>,
) -> Result<(), Error> {
    let json = cli.json;
    if let Command::Discover = cli.command {
        return output::boards(out, &(deps.browse)(), json).map_err(io_error);
    }
    // Updating this tool does not involve a board, so it needs no settings, token or address.
    if let Command::Update(UpdateCmd::Cli { version }) = &cli.command {
        return update_this_tool(deps, version.as_deref(), json, out);
    }
    if let Command::ClaudeUsage {
        claude,
        job: Some(job),
    } = &cli.command
    {
        return background_job(cli, deps, claude.as_deref(), job, out);
    }
    let file = deps
        .settings_file
        .as_ref()
        .map_err(|e| Error::User(e.clone()))?;
    let settings = settings::Settings::load(file.as_deref(), &*deps.env)?;
    let sends_usage = matches!(cli.command, Command::ClaudeUsage { .. });
    let limit = sends_usage.then_some(claude_usage::TOKEN_TIMEOUT);
    let token = settings.token(&|command| (deps.run_command)(command, limit))?;
    let (url, found) =
        discover::pick_url(cli.url.clone().or(settings.url.clone()), || (deps.browse)())?;
    // Not said by `claude-usage`, whose background job would add the line to its log at every run.
    if let Some(board) = found.filter(|_| !sends_usage) {
        writeln!(
            err,
            "using {} ({}:{}) found by discovery",
            output::printable(&board.hostname),
            board.address,
            board.port
        )
        .map_err(io_error)?;
    }
    let transport = Arc::new(if sends_usage {
        UreqTransport::with_timeout(&url, &token, claude_usage::BOARD_TIMEOUT)
    } else {
        UreqTransport::new(&url, &token)
    });
    let result = command(cli, deps, transport.clone(), out);
    *board_release = transport.release();
    result
}

/// Run a command against a transport, after connecting to the board to agree on the API version.
pub fn command(
    cli: &Cli,
    deps: &Deps,
    transport: Arc<dyn Transport>,
    out: &mut dyn Write,
) -> Result<(), Error> {
    let json = cli.json;
    let api = Api::connect(transport)?;
    let sleeper = &*deps.sleeper;
    let applied = |out: &mut dyn Write, result: Result<Applied, SaveError>| {
        let applied = result?;
        output::applied(out, &applied.config_state, json).map_err(io_error)
    };
    match &cli.command {
        Command::Status => output::status(out, &api.status()?, api.version, json).map_err(io_error),
        Command::Reload => {
            api.reload()?;
            writeln!(out, "reloading").map_err(io_error)
        }
        Command::Reboot => {
            api.reboot()?;
            writeln!(out, "rebooting").map_err(io_error)
        }
        Command::Discover => Ok(()),
        Command::Update(UpdateCmd::Check) => {
            update_cmds::run(&api, sleeper, UpdateAction::Check, json, out)
        }
        Command::Update(UpdateCmd::Apply) => {
            update_cmds::run(&api, sleeper, UpdateAction::Apply, json, out)
        }
        // `execute` answers this before a board is contacted; the arm is here for a call made to `command` directly.
        Command::Update(UpdateCmd::Cli { version }) => {
            update_this_tool(deps, version.as_deref(), json, out)
        }
        // `execute` answers `install` and `remove` before a board is contacted.
        Command::ClaudeUsage { claude, .. } => claude_usage::run(
            &api,
            &*deps.ask_claude,
            claude.as_deref().unwrap_or("claude"),
            json,
            out,
        ),
        Command::Version => update_cmds::version(&api, json, out),
        Command::Config(cmd) => match cmd {
            ConfigCmd::Show => output::pretty(out, &api.config()?).map_err(io_error),
            ConfigCmd::Get { path: p } => {
                let config = api.config()?;
                let value = path::get(&config, &path::parse(p)?)?;
                match value {
                    Value::String(s) if !json => writeln!(out, "{s}").map_err(io_error),
                    other => output::pretty(out, other).map_err(io_error),
                }
            }
            ConfigCmd::Set {
                path: p,
                value,
                string,
            } => {
                let segments = path::parse(p)?;
                let new = parse_value(value, *string);
                applied(
                    out,
                    save::apply(&api, sleeper, |c| path::set(c, &segments, new)),
                )
            }
            ConfigCmd::Edit => match config_edit::edit(&api, sleeper, &*deps.editor)? {
                Some(result) => output::applied(out, &result.config_state, json).map_err(io_error),
                None => writeln!(out, "no changes").map_err(io_error),
            },
            ConfigCmd::Pull { file } => {
                let text = config_edit::to_text(&api.config()?)?;
                match file {
                    Some(file) => std::fs::write(file, text)
                        .map_err(|e| Error::User(format!("cannot write {}: {e}", file.display()))),
                    None => write!(out, "{text}").map_err(io_error),
                }
            }
            ConfigCmd::Push { file } => {
                applied(out, save::submit(&api, sleeper, &read_json(file)?))
            }
            ConfigCmd::Validate { file } => {
                let errors = api.validate(&read_json(file)?)?;
                if !errors.is_empty() {
                    return Err(matrix_core::Error::Invalid(errors).into());
                }
                if json {
                    output::json_line(out, &serde_json::json!({"valid": true})).map_err(io_error)
                } else {
                    writeln!(out, "valid").map_err(io_error)
                }
            }
        },
        Command::App(cmd) => match cmd {
            AppCmd::List => {
                output::entries(out, &apps::list(&api.config()?)?, json).map_err(io_error)
            }
            AppCmd::Add {
                kind,
                name,
                pairs,
                string,
            } => {
                let fields = pairs
                    .iter()
                    .map(|p| key_value(p, *string))
                    .collect::<Result<Vec<_>, _>>()?;
                applied(
                    out,
                    save::apply(&api, sleeper, |c| apps::add(c, kind, name, fields)),
                )
            }
            AppCmd::Remove { name } => {
                applied(out, save::apply(&api, sleeper, |c| apps::remove(c, name)))
            }
            AppCmd::Move { name, after } => applied(
                out,
                save::apply(&api, sleeper, |c| apps::move_after(c, name, after)),
            ),
            AppCmd::Name { position, name } => applied(
                out,
                save::apply(&api, sleeper, |c| apps::set_name(c, *position, name)),
            ),
        },
        Command::Log(cmd) => match cmd {
            LogCmd::Show { n } => log_follow::show(&api, *n, json, out),
            LogCmd::Follow { n } => {
                log_follow::follow(&api, *n, json, sleeper, &*deps.keep_going, out)
            }
        },
    }
}

fn key_value(pair: &str, as_string: bool) -> Result<(String, Value), Error> {
    match pair.split_once('=') {
        Some((key, value)) if !key.is_empty() => {
            Ok((key.to_string(), parse_value(value, as_string)))
        }
        _ => Err(Error::User(format!("`{pair}` is not key=value"))),
    }
}

fn read_json(file: &PathBuf) -> Result<Value, Error> {
    let text = std::fs::read_to_string(file)
        .map_err(|e| Error::User(format!("cannot read {}: {e}", file.display())))?;
    serde_json::from_str(&text)
        .map_err(|e| Error::User(format!("{} is not valid JSON: {e}", file.display())))
}
