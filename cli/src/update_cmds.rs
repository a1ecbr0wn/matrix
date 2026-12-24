//! `matrixctl update check|apply` and `matrixctl version`.

use std::io::{self, Write};

use matrix_core::client::{Api, UpdateAction, UpdateStatus};
use matrix_core::save::Sleeper;
use matrix_core::update::{Outcome, release, request};
use serde_json::json;

use crate::error::Error;
use crate::output::{json_line, printable};

/// The write error that ends a command, as the tool reports it.
fn io_error(e: io::Error) -> Error {
    Error::User(format!("cannot write output: {e}"))
}

/// The release the board says it runs, cleaned for printing, or `unknown`.
fn running(update: &Option<UpdateStatus>) -> String {
    release(update).map_or_else(|| "unknown".to_string(), |v| printable(v))
}

/// Ask the board to check for, or install, an update, wait for it to say what came of it, and print that.
///
/// `api` talks to the board, `sleeper` paces the wait, `action` says what to ask, `json` chooses JSON output over text,
/// and `out` receives the report. After an `apply` a restart is the install, and is a success only if the board now runs
/// a different release than before; a check never restarts the board, so any restart during one is an error. A failed or
/// rejected update, and a board that says nothing in time, are errors too.
pub fn run(
    api: &Api,
    sleeper: &dyn Sleeper,
    action: UpdateAction,
    json: bool,
    out: &mut dyn Write,
) -> Result<(), Error> {
    match request(api, sleeper, action)? {
        Outcome::Finished(update) => report_outcome(&update, json, out),
        Outcome::Updated { .. } | Outcome::NotUpdated(_) if action == UpdateAction::Check => {
            Err(Error::User(
                "the board restarted while it was checking; ask again once it is back".into(),
            ))
        }
        Outcome::Updated { previous, update } => {
            report_restart(previous.as_deref(), &update, json, out)
        }
        Outcome::NotUpdated(update) => Err(Error::User(format!(
            "the board restarted but is still running {}; the update was not applied, see `matrixctl log show`",
            running(&update)
        ))),
        Outcome::NoAnswer(Some(why)) => {
            Err(Error::User(format!("the board stopped answering: {why}")))
        }
        Outcome::NoAnswer(None) => Err(Error::User(
            "the board did not say what came of the request within two minutes; see `matrixctl log show`".into(),
        )),
    }
}

/// Print what a finished attempt came to: the result, the release the board runs and the latest it has seen.
/// An attempt the board reports as not `ok` (a failure, or a rejected release) is returned as an error instead.
fn report_outcome(
    update: &Option<UpdateStatus>,
    json: bool,
    out: &mut dyn Write,
) -> Result<(), Error> {
    let result = update
        .as_ref()
        .and_then(|u| u.result.as_deref())
        .map_or_else(|| "no result given".to_string(), printable);
    if update.as_ref().and_then(|u| u.ok) == Some(false) {
        return Err(Error::User(format!("the board reports: {result}")));
    }
    if json {
        return json_line(out, &json!({ "update": update })).map_err(io_error);
    }
    let latest = update
        .as_ref()
        .and_then(|u| u.latest.as_deref())
        .map_or_else(|| "unknown".to_string(), printable);
    writeln!(out, "update:   {result}").map_err(io_error)?;
    writeln!(out, "running:  {}", running(update)).map_err(io_error)?;
    writeln!(out, "latest:   {latest}").map_err(io_error)
}

/// Report that the board restarted into the release in `update`, from the release `previous`, if it named one.
fn report_restart(
    previous: Option<&str>,
    update: &Option<UpdateStatus>,
    json: bool,
    out: &mut dyn Write,
) -> Result<(), Error> {
    if json {
        return json_line(
            out,
            &json!({ "restarted": true, "previous": previous, "update": update }),
        )
        .map_err(io_error);
    }
    writeln!(
        out,
        "the board restarted; running {} (was {})",
        running(update),
        previous.map_or_else(|| "unknown".to_string(), printable)
    )
    .map_err(io_error)
}

/// Print this tool's version and the release the board runs.
pub fn version(api: &Api, json: bool, out: &mut dyn Write) -> Result<(), Error> {
    let board = running(&api.status()?.update);
    let tool = env!("CARGO_PKG_VERSION");
    if json {
        return json_line(out, &json!({ "matrixctl": tool, "board": board })).map_err(io_error);
    }
    writeln!(out, "matrixctl  v{tool}").map_err(io_error)?;
    writeln!(out, "board      {board}").map_err(io_error)
}

#[cfg(test)]
mod tests {
    use super::*;
    use matrix_core::Error as Core;
    use matrix_core::client::Reply;
    use matrix_core::testing::{CountingSleeper, Fake, reply};
    use matrix_core::update::DEADLINE;

    const VERSIONS: &str = r#"{"versions":[1]}"#;

    /// A status answer: the boot id, the last-checked time and the result, each as JSON text, on release v0.1.3.
    fn status(boot: &str, checked: &str, result: &str) -> String {
        format!(
            r#"{{"boot":"{boot}","update":{{"state":"idle","version":"v0.1.3","latest":"v0.2.0","checked":{checked},"result":{result},"ok":true}}}}"#
        )
    }

    /// A status answer for a board that came back from a restart on `version`.
    fn restarted(boot: &str, version: &str) -> String {
        format!(r#"{{"boot":"{boot}","update":{{"state":"pending","version":"{version}"}}}}"#)
    }

    /// The first two replies of every run: the versions, and the status before the request.
    fn start() -> Vec<Result<Reply, Core>> {
        vec![
            reply(200, VERSIONS),
            reply(200, &status("a", "null", "null")),
        ]
    }

    /// Run `action` against a board that gives `replies` after the start, and return the error text or the output.
    fn outcome(
        action: UpdateAction,
        replies: Vec<Result<Reply, Core>>,
        json: bool,
    ) -> Result<String, String> {
        let mut all = start();
        all.extend(replies);
        let fake = Fake::new(all);
        let api = Api::connect(fake.clone()).unwrap();
        let mut out = Vec::new();
        run(&api, &CountingSleeper::default(), action, json, &mut out)
            .map(|()| String::from_utf8(out).unwrap())
            .map_err(|e| e.to_string())
    }

    #[test]
    fn a_check_waits_for_the_boards_last_checked_time_to_change_and_prints_the_outcome() {
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, &status("a", "null", "null")),
            reply(202, r#"{"requested":"check"}"#),
            reply(200, &status("a", "null", "null")),
            reply(
                200,
                &status("a", r#""2026-12-07T03:00:00""#, r#""v0.2.0 available""#),
            ),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        let sleeper = CountingSleeper::default();
        let mut out = Vec::new();
        run(&api, &sleeper, UpdateAction::Check, false, &mut out).unwrap();
        assert_eq!(
            String::from_utf8(out).unwrap(),
            "update:   v0.2.0 available\nrunning:  v0.1.3\nlatest:   v0.2.0\n"
        );
        assert_eq!(sleeper.sleeps(), 2);
        assert_eq!(
            fake.requests(),
            [
                "GET /versions",
                "GET /v1/status",
                "POST /v1/update/check",
                "GET /v1/status",
                "GET /v1/status"
            ]
        );
    }

    #[test]
    fn an_outcome_already_there_at_the_first_look_is_reported() {
        let result = outcome(
            UpdateAction::Check,
            vec![
                reply(202, "{}"),
                reply(200, &status("a", r#""now""#, r#""up to date at v0.1.3""#)),
            ],
            false,
        );
        assert!(result.unwrap().contains("update:   up to date at v0.1.3"));
    }

    #[test]
    fn an_apply_that_restarts_the_board_into_a_new_release_is_a_success() {
        let result = outcome(
            UpdateAction::Apply,
            vec![
                reply(202, "{}"),
                Err(Core::Network("connection refused".into())),
                Err(Core::Timeout(None)),
                reply(200, &restarted("b", "v0.2.0")),
            ],
            false,
        );
        assert_eq!(
            result.unwrap(),
            "the board restarted; running v0.2.0 (was v0.1.3)\n"
        );
    }

    #[test]
    fn a_restart_as_json_names_both_releases() {
        let result = outcome(
            UpdateAction::Apply,
            vec![reply(202, "{}"), reply(200, &restarted("b", "v0.2.0"))],
            true,
        );
        let value: serde_json::Value = serde_json::from_str(&result.unwrap()).unwrap();
        assert_eq!(value["restarted"], true);
        assert_eq!(value["previous"], "v0.1.3");
        assert_eq!(value["update"]["version"], "v0.2.0");
    }

    #[test]
    fn a_restart_that_leaves_the_same_release_running_is_not_a_success() {
        let result = outcome(
            UpdateAction::Apply,
            vec![reply(202, "{}"), reply(200, &restarted("b", "v0.1.3"))],
            false,
        );
        let error = result.unwrap_err();
        assert!(
            error.contains("still running v0.1.3") && error.contains("not applied"),
            "{error}"
        );
    }

    #[test]
    fn a_restart_during_a_check_is_an_error_since_a_check_never_restarts_the_board() {
        let result = outcome(
            UpdateAction::Check,
            vec![reply(202, "{}"), reply(200, &restarted("b", "v0.1.3"))],
            false,
        );
        assert!(
            result
                .unwrap_err()
                .contains("restarted while it was checking")
        );
    }

    #[test]
    fn a_board_that_gave_no_boot_id_before_is_not_taken_to_have_restarted() {
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, r#"{"update":{"version":"v0.1.3"}}"#),
            reply(202, "{}"),
            reply(200, &status("a", r#""now""#, r#""up to date at v0.1.3""#)),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        let mut out = Vec::new();
        run(
            &api,
            &CountingSleeper::default(),
            UpdateAction::Check,
            false,
            &mut out,
        )
        .unwrap();
        assert!(String::from_utf8(out).unwrap().contains("up to date"));
    }

    #[test]
    fn a_failure_the_board_reports_is_an_error_with_its_words() {
        let failed = r#"{"boot":"a","update":{"version":"v0.1.3","checked":"now","result":"failed: HTTP 404 from github.com","ok":false}}"#;
        let result = outcome(
            UpdateAction::Apply,
            vec![reply(202, "{}"), reply(200, failed)],
            false,
        );
        assert_eq!(
            result.unwrap_err(),
            "the board reports: failed: HTTP 404 from github.com"
        );
    }

    #[test]
    fn a_rejected_release_is_an_error_too() {
        let rejected = r#"{"boot":"a","update":{"version":"v0.1.3","checked":"now","result":"v0.2.0 was rejected after a failed start, so it is not tried again","ok":false}}"#;
        let result = outcome(
            UpdateAction::Apply,
            vec![reply(202, "{}"), reply(200, rejected)],
            false,
        );
        assert!(result.unwrap_err().contains("was rejected"));
    }

    #[test]
    fn a_refused_request_stops_at_once_with_the_reason() {
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, &status("a", "null", "null")),
            reply(409, r#"{"error":"updating is switched off"}"#),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        let sleeper = CountingSleeper::default();
        let error = run(&api, &sleeper, UpdateAction::Check, false, &mut Vec::new())
            .unwrap_err()
            .to_string();
        assert_eq!(error, "the board will not update: updating is switched off");
        assert_eq!(sleeper.sleeps(), 0);
    }

    #[test]
    fn a_board_that_never_reports_an_outcome_is_given_up_on_after_the_deadline() {
        let mut replies = start();
        replies.push(reply(202, "{}"));
        replies.extend((0..DEADLINE.as_secs()).map(|_| reply(200, &status("a", "null", "null"))));
        let fake = Fake::new(replies);
        let api = Api::connect(fake.clone()).unwrap();
        let sleeper = CountingSleeper::default();
        let error = run(&api, &sleeper, UpdateAction::Check, false, &mut Vec::new())
            .unwrap_err()
            .to_string();
        assert!(error.contains("within two minutes"), "{error}");
        assert_eq!(sleeper.now(), DEADLINE);
    }

    #[test]
    fn a_board_that_stops_answering_is_reported_as_such_with_the_last_error() {
        let mut replies = start();
        replies.push(reply(202, "{}"));
        replies
            .extend((0..DEADLINE.as_secs()).map(|_| Err(Core::Network("no route to host".into()))));
        let fake = Fake::new(replies);
        let api = Api::connect(fake.clone()).unwrap();
        let error = run(
            &api,
            &CountingSleeper::default(),
            UpdateAction::Apply,
            false,
            &mut Vec::new(),
        )
        .unwrap_err()
        .to_string();
        assert_eq!(
            error,
            "the board stopped answering: cannot reach the board: no route to host"
        );
    }

    #[test]
    fn a_wrong_token_or_a_server_error_while_waiting_is_an_error_at_once() {
        for answer in [
            reply(401, ""),
            reply(500, r#"{"error":"the request failed"}"#),
        ] {
            let result = outcome(UpdateAction::Check, vec![reply(202, "{}"), answer], false);
            assert!(result.is_err());
        }
    }

    #[test]
    fn the_outcome_as_json_is_the_boards_update_status() {
        let result = outcome(
            UpdateAction::Check,
            vec![
                reply(202, "{}"),
                reply(200, &status("a", r#""now""#, r#""up to date at v0.1.3""#)),
            ],
            true,
        );
        let value: serde_json::Value = serde_json::from_str(&result.unwrap()).unwrap();
        assert_eq!(value["update"]["result"], "up to date at v0.1.3");
        assert_eq!(value["update"]["version"], "v0.1.3");
    }

    #[test]
    fn version_shows_the_tool_and_the_board() {
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, &status("a", "null", "null")),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        let mut out = Vec::new();
        version(&api, false, &mut out).unwrap();
        assert_eq!(
            String::from_utf8(out).unwrap(),
            format!(
                "matrixctl  v{}\nboard      v0.1.3\n",
                env!("CARGO_PKG_VERSION")
            )
        );
    }

    #[test]
    fn version_says_unknown_for_a_board_that_does_not_report_one() {
        let fake = Fake::new(vec![reply(200, VERSIONS), reply(200, r#"{"uptime_s":1}"#)]);
        let api = Api::connect(fake.clone()).unwrap();
        let mut out = Vec::new();
        version(&api, true, &mut out).unwrap();
        let value: serde_json::Value = serde_json::from_slice(&out).unwrap();
        assert_eq!(value["board"], "unknown");
        assert_eq!(value["matrixctl"], env!("CARGO_PKG_VERSION"));
    }
}
