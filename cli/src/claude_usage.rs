//! `matrixctl claude-usage`: ask Claude Code how much of the subscription's limits is used, and send it to the board.
//!
//! Claude Code's own `/usage` command is run without a session. It uses the sign-in Claude Code already has, so this
//! tool never reads or holds Claude credentials.

use std::io::{self, Read, Write};
use std::process::{Command, ExitStatus, Stdio};
use std::sync::mpsc;
use std::time::{Duration, Instant};

use matrix_core::client::{Api, sanitize};
use serde_json::{Number, Value, json};

use crate::error::Error;
use crate::output::json_line;

/// How long Claude Code may take to answer; it normally takes about 12 seconds.
const CLAUDE_TIMEOUT: Duration = Duration::from_secs(60);
/// How long the board may take to answer each request. It answers nothing while it fetches data for another app.
pub const BOARD_TIMEOUT: Duration = Duration::from_secs(15);
/// How long `token_cmd` may take here. In the background nobody can answer a prompt it shows, and while one run waits
/// the next ones do not start.
pub const TOKEN_TIMEOUT: Duration = Duration::from_secs(60);
const POLL_INTERVAL: Duration = Duration::from_millis(50);
/// `/usage` run as a single command. The flags keep Claude Code from saving a session, starting MCP servers and
/// running the user's hooks.
const ARGUMENTS: [&str; 8] = [
    "--print",
    "--output-format",
    "json",
    "--no-session-persistence",
    "--strict-mcp-config",
    "--setting-sources",
    "",
    "/usage",
];
const FIVE_HOUR_LINE: &str = "Current session:";
const SEVEN_DAY_LINE: &str = "Current week (all models):";

/// The percentage used of each limit, or `None` for a limit Claude Code did not report.
#[derive(Debug, Clone, PartialEq)]
pub struct Usage {
    pub five_hour: Option<Number>,
    pub seven_day: Option<Number>,
}

impl Usage {
    /// The body of `PUT /claude-usage`.
    pub fn to_json(&self) -> Value {
        json!({"five_hour": self.five_hour, "seven_day": self.seven_day})
    }
}

/// Run `/usage` with the Claude Code at `program` and return what it printed, or why there is nothing to read.
pub fn ask(program: &str) -> Result<String, String> {
    let folder = tempfile::tempdir().map_err(|e| format!("cannot make a temporary folder: {e}"))?;
    let mut command = Command::new(program);
    command.args(ARGUMENTS).current_dir(folder.path());
    let output = output_within(command, CLAUDE_TIMEOUT)?;
    // Claude Code reports most failures in the same JSON as an answer, where `read` finds the reason.
    if !output.status.success() && serde_json::from_str::<Value>(output.text.trim()).is_err() {
        let why = sanitize(&format!("{} {}", output.errors, output.text));
        return Err(format!("it stopped with {}: {why}", output.status));
    }
    Ok(output.text)
}

/// How a program ended, its output text and its error text.
#[derive(Debug)]
pub struct Finished {
    pub status: ExitStatus,
    pub text: String,
    pub errors: String,
}

/// Read all of `pipe` on another thread, so that a full pipe cannot stop the program that writes to it and a program
/// that hangs cannot stop this one.
fn read_aside(mut pipe: impl Read + Send + 'static) -> mpsc::Receiver<io::Result<Vec<u8>>> {
    let (sender, receiver) = mpsc::channel();
    std::thread::spawn(move || {
        let mut bytes = Vec::new();
        let result = pipe.read_to_end(&mut bytes).map(|_| bytes);
        let _ = sender.send(result);
    });
    receiver
}

/// Run `command` with no input to its end. It is stopped, and an error given, when it has not finished within `limit`.
pub fn output_within(mut command: Command, limit: Duration) -> Result<Finished, String> {
    let started = Instant::now();
    let mut child = command
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("it could not be started: {e}"))?;
    let stdout = read_aside(child.stdout.take().ok_or("its output cannot be read")?);
    let stderr = read_aside(child.stderr.take().ok_or("its errors cannot be read")?);
    let too_long = || format!("it did not finish within {} seconds", limit.as_secs());
    let status = loop {
        if let Some(status) = child.try_wait().map_err(|e| e.to_string())? {
            break status;
        }
        if started.elapsed() >= limit {
            let _ = child.kill();
            let _ = child.wait();
            return Err(too_long());
        }
        std::thread::sleep(POLL_INTERVAL);
    };
    let left = || limit.saturating_sub(started.elapsed());
    let bytes = stdout
        .recv_timeout(left())
        .map_err(|_| too_long())?
        .map_err(|e| format!("its output cannot be read: {e}"))?;
    let text = String::from_utf8(bytes).map_err(|_| "its output is not text".to_string())?;
    // The errors only explain a failure, so not having them is not one.
    let errors = match stderr.recv_timeout(left()) {
        Ok(Ok(bytes)) => String::from_utf8_lossy(&bytes).into_owned(),
        _ => String::new(),
    };
    Ok(Finished {
        status,
        text,
        errors,
    })
}

/// The percentages in Claude Code's JSON answer. An error when it is not such an answer, when Claude Code reports an
/// error, when the text went to a model instead of being run as a command, or when it holds neither limit.
pub fn read(answer: &str) -> Result<Usage, Error> {
    let answer: Value = serde_json::from_str(answer.trim())
        .map_err(|_| Error::User("Claude Code's answer was not JSON".into()))?;
    let text = answer["result"].as_str().unwrap_or_default();
    if answer["is_error"].as_bool() == Some(true) {
        return Err(Error::User(format!(
            "Claude Code reported an error: {}",
            sanitize(text)
        )));
    }
    if answer["num_turns"].as_u64().unwrap_or(0) != 0 {
        return Err(Error::User(
            "Claude Code did not run /usage as a command".into(),
        ));
    }
    let usage = Usage {
        five_hour: percentage(text, FIVE_HOUR_LINE)?,
        seven_day: percentage(text, SEVEN_DAY_LINE)?,
    };
    if usage.five_hour.is_none() && usage.seven_day.is_none() {
        return Err(Error::User(
            "Claude Code's answer had no usage limits in it".into(),
        ));
    }
    Ok(usage)
}

/// The number before `% used` on the line of `text` that starts with `label`; `None` when there is no such line, and
/// an error when the line does not hold a percentage.
fn percentage(text: &str, label: &str) -> Result<Option<Number>, Error> {
    let Some(rest) = text
        .lines()
        .find_map(|line| line.trim().strip_prefix(label))
    else {
        return Ok(None);
    };
    rest.split_once("% used")
        .and_then(|(number, _)| number.trim().parse::<Number>().ok())
        .filter(|number| number.as_f64().is_some_and(|n| n >= 0.0))
        .map(Some)
        .ok_or_else(|| {
            Error::User(format!(
                "cannot read a percentage in Claude Code's answer: {}",
                sanitize(&format!("{label}{rest}"))
            ))
        })
}

/// Ask Claude Code once through `ask`, send the numbers to the board and print them.
pub fn run(
    api: &Api,
    ask: &dyn Fn(&str) -> Result<String, String>,
    program: &str,
    json: bool,
    out: &mut dyn Write,
) -> Result<(), Error> {
    let answer = ask(program).map_err(|e| {
        Error::User(format!(
            "cannot ask Claude Code ({}): {e}",
            sanitize(program)
        ))
    })?;
    let usage = read(&answer)?;
    let shown = api.claude_usage(&usage.to_json())?;
    print(out, &usage, shown, json).map_err(|e| Error::User(format!("cannot write output: {e}")))
}

fn print(out: &mut dyn Write, usage: &Usage, shown: bool, json: bool) -> io::Result<()> {
    if json {
        let mut value = usage.to_json();
        value["shown"] = shown.into();
        return json_line(out, &value);
    }
    let text = |value: &Option<Number>| match value {
        Some(number) => format!("{number}%"),
        None => "--".to_string(),
    };
    writeln!(out, "5h: {}", text(&usage.five_hour))?;
    writeln!(out, "7d: {}", text(&usage.seven_day))?;
    if !shown {
        writeln!(out, "the board has no claude_usage app to show them")?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    const SESSION: &str =
        "Current session: 55% used · 4h 54m of 5h · resets Dec 22 at 2pm (Europe/London)";
    const WEEK: &str =
        "Current week (all models): 17% used · day 2 of 7 · resets Dec 27 at 3pm (Europe/London)";

    fn answer(lines: &[&str]) -> String {
        json!({"is_error": false, "num_turns": 0, "result": lines.join("\n")}).to_string()
    }

    fn body(lines: &[&str]) -> String {
        read(&answer(lines)).unwrap().to_json().to_string()
    }

    fn refusal(answer: &str) -> String {
        read(answer).unwrap_err().to_string()
    }

    #[test]
    fn both_lines_are_read_from_among_the_others() {
        let lines = [
            "You are currently using your subscription",
            "",
            SESSION,
            WEEK,
            "Current week (Opus): 3% used",
            "  75%  Start fresh when you switch tasks",
        ];
        assert_eq!(body(&lines), r#"{"five_hour":55,"seven_day":17}"#);
    }

    #[test]
    fn a_missing_line_leaves_that_limit_without_a_value() {
        assert_eq!(body(&[SESSION]), r#"{"five_hour":55,"seven_day":null}"#);
        assert_eq!(body(&[WEEK]), r#"{"five_hour":null,"seven_day":17}"#);
    }

    #[test]
    fn a_decimal_percentage_is_kept() {
        assert_eq!(
            body(&["Current session: 0.5% used"]),
            r#"{"five_hour":0.5,"seven_day":null}"#
        );
    }

    #[test]
    fn an_answer_that_cannot_be_read_is_refused() {
        assert!(refusal("Not logged in").contains("not JSON"));
        assert!(refusal(&answer(&["Nothing here"])).contains("no usage limits"));
        assert!(refusal("{}").contains("no usage limits"));
        for line in [
            "Current session: about half",
            "Current session: % used",
            "Current session: -5% used",
            "Current session: 5 5% used",
        ] {
            let message = refusal(&answer(&[line, WEEK]));
            assert!(message.contains(line), "{message}");
        }
    }

    #[test]
    fn an_error_and_a_model_turn_are_refused() {
        let error = json!({"is_error": true, "num_turns": 0, "result": "Not logged in\u{1b}"});
        assert_eq!(
            refusal(&error.to_string()),
            "Claude Code reported an error: Not logged in"
        );
        let turn = json!({"is_error": false, "num_turns": 1, "result": SESSION});
        assert!(refusal(&turn.to_string()).contains("did not run /usage"));
    }

    #[cfg(unix)]
    fn shell(script: &str) -> Command {
        let mut command = Command::new("sh");
        command.args(["-c", script]);
        command
    }

    #[cfg(unix)]
    #[test]
    fn a_program_that_takes_too_long_is_stopped() {
        let started = Instant::now();
        let error = output_within(shell("sleep 30"), Duration::from_millis(200)).unwrap_err();
        assert!(error.contains("did not finish"), "{error}");
        // The program has ended, but something it started still holds its output open.
        let error = output_within(shell("sleep 5 &"), Duration::from_millis(300)).unwrap_err();
        assert!(error.contains("did not finish"), "{error}");
        assert!(started.elapsed() < Duration::from_secs(4));
    }

    #[cfg(unix)]
    #[test]
    fn output_larger_than_a_pipe_is_read_and_a_failure_is_told() {
        let script = "head -c 300000 /dev/zero | tr '\\0' x; exit 3";
        let output = output_within(shell(script), Duration::from_secs(20)).unwrap();
        assert_eq!(output.status.code(), Some(3));
        assert_eq!(output.text.len(), 300_000);
    }

    #[cfg(unix)]
    #[test]
    fn a_claude_that_fails_without_an_answer_says_why() {
        use std::os::unix::fs::PermissionsExt;
        let folder = tempfile::tempdir().unwrap();
        let program = folder.path().join("claude");
        let script = "#!/bin/sh\necho 'unknown option --setting-sources' >&2\nexit 1\n";
        std::fs::write(&program, script).unwrap();
        std::fs::set_permissions(&program, std::fs::Permissions::from_mode(0o755)).unwrap();
        let error = ask(program.to_str().unwrap()).unwrap_err();
        assert!(
            error.contains("exit status: 1") && error.contains("unknown option"),
            "{error}"
        );
    }

    #[test]
    fn a_program_that_is_not_there_is_an_error() {
        let error = ask("/no/such/claude").unwrap_err();
        assert!(error.contains("could not be started"), "{error}");
    }
}
