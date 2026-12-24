//! Asking the board to update itself, and waiting for what comes of it.

use std::time::Duration;

use crate::client::{Api, UpdateAction, UpdateStatus};
use crate::error::Error;
use crate::save::{Sleeper, refuse_cancelled};

/// How long to wait between looks at the board's status while it works.
pub const POLL_INTERVAL: Duration = Duration::from_secs(1);
/// How long to wait for the board to say what came of a request: two minutes, since an install downloads each
/// changed file. Measured by the sleeper's clock, so a slow or unreachable board cannot stretch it.
pub const DEADLINE: Duration = Duration::from_secs(120);

/// What came of a request that the board accepted.
#[derive(Debug, Clone, PartialEq)]
pub enum Outcome {
    /// The board finished without a restart. Its own account says what it did and whether that went well.
    Finished(Option<UpdateStatus>),
    /// The board restarted and runs a different release: `previous` is the one before, if it named it.
    Updated {
        previous: Option<String>,
        update: Option<UpdateStatus>,
    },
    /// The board restarted, but runs the release it ran before, or names none.
    NotUpdated(Option<UpdateStatus>),
    /// The board said nothing within `DEADLINE`: the error of the last look, or `None` if it answered that one.
    NoAnswer(Option<Error>),
}

/// The time the board last looked for an update, as it reports it, or `None` if it has not.
fn checked(update: &Option<UpdateStatus>) -> Option<&String> {
    update.as_ref().and_then(|u| u.checked.as_ref())
}

/// The release the board says it runs, if it says.
pub fn release(update: &Option<UpdateStatus>) -> Option<&String> {
    update.as_ref().and_then(|u| u.version.as_ref())
}

/// Ask the board at `api` to do `action`, and wait for it to say what came of it.
///
/// `sleeper` paces the polling and times the `DEADLINE`. The board acts at its next step, so this reads the status
/// until its last-checked time changes, or its boot id changes (it restarts after an install, and is unreachable for a
/// while, which is not an error). A request that the board refuses, or any other failure while waiting, is an error, and
/// so is cancelling: the board still does what it was asked if `Cancelled` says that was sent.
pub fn request(api: &Api, sleeper: &dyn Sleeper, action: UpdateAction) -> Result<Outcome, Error> {
    refuse_cancelled(sleeper, false)?;
    let before = api.status()?;
    refuse_cancelled(sleeper, false)?;
    api.update(action)?;
    let started = sleeper.now();
    let mut last_error = None;
    while sleeper.now().saturating_sub(started) < DEADLINE {
        sleeper.sleep(POLL_INTERVAL);
        refuse_cancelled(sleeper, true)?;
        let now = match api.status() {
            Ok(now) => now,
            // The board is restarting, or busy downloading; look again.
            Err(e @ (Error::Network(_) | Error::Timeout(_))) => {
                last_error = Some(e);
                continue;
            }
            Err(other) => return Err(other),
        };
        last_error = None;
        // A board that gave no boot id before cannot be told to have restarted.
        if before.boot.is_some() && now.boot != before.boot {
            let previous = release(&before.update);
            let running = release(&now.update);
            return Ok(if running.is_none() || running == previous {
                Outcome::NotUpdated(now.update)
            } else {
                Outcome::Updated {
                    previous: previous.cloned(),
                    update: now.update,
                }
            });
        }
        if checked(&now.update) != checked(&before.update) {
            return Ok(Outcome::Finished(now.update));
        }
    }
    Ok(Outcome::NoAnswer(last_error))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::client::Reply;
    use crate::testing::{CountingSleeper, Fake, reply};

    /// An update status for a board on `version` that last looked at `checked`.
    fn update(version: &str, checked: Option<&str>) -> UpdateStatus {
        UpdateStatus {
            state: Some("idle".into()),
            version: Some(version.into()),
            checked: checked.map(String::from),
            ..UpdateStatus::default()
        }
    }

    /// The board's status answer for boot `boot` with `update`.
    fn status(boot: &str, update: &UpdateStatus) -> Result<Reply, Error> {
        let update = serde_json::to_string(update).unwrap();
        reply(200, &format!(r#"{{"boot":"{boot}","update":{update}}}"#))
    }

    /// Ask a board on v0.1.3, in boot `a`, to install a release, when it gives `replies` after accepting. Returns the
    /// outcome and how long the wait took.
    fn apply(replies: Vec<Result<Reply, Error>>) -> (Result<Outcome, Error>, Duration) {
        let mut all = vec![
            reply(200, r#"{"versions":[1]}"#),
            status("a", &update("v0.1.3", None)),
            reply(202, "{}"),
        ];
        all.extend(replies);
        let fake = Fake::new(all);
        let api = Api::connect(fake.clone()).unwrap();
        let sleeper = CountingSleeper::default();
        let outcome = request(&api, &sleeper, UpdateAction::Apply);
        (outcome, sleeper.now())
    }

    #[test]
    fn a_changed_last_checked_time_means_finished() {
        let done = update("v0.1.3", Some("now"));
        let (outcome, waited) = apply(vec![
            status("a", &update("v0.1.3", None)),
            status("a", &done),
        ]);
        assert_eq!(outcome, Ok(Outcome::Finished(Some(done))));
        assert_eq!(waited, POLL_INTERVAL * 2);
    }

    #[test]
    fn a_restart_on_another_release_means_updated() {
        let new = update("v0.2.0", None);
        let (outcome, _) = apply(vec![
            Err(Error::Network("connection refused".into())),
            status("b", &new),
        ]);
        assert_eq!(
            outcome,
            Ok(Outcome::Updated {
                previous: Some("v0.1.3".into()),
                update: Some(new),
            })
        );
    }

    #[test]
    fn a_restart_on_the_same_release_or_an_unnamed_one_means_not_updated() {
        let same = update("v0.1.3", None);
        assert_eq!(
            apply(vec![status("b", &same)]).0,
            Ok(Outcome::NotUpdated(Some(same)))
        );
        assert_eq!(
            apply(vec![reply(200, r#"{"boot":"b"}"#)]).0,
            Ok(Outcome::NotUpdated(None))
        );
    }

    #[test]
    fn silence_until_the_deadline_is_no_answer_with_the_last_error_if_any() {
        let looks = DEADLINE.as_secs();
        let quiet = (0..looks).map(|_| status("a", &update("v0.1.3", None)));
        assert_eq!(
            apply(quiet.collect()),
            (Ok(Outcome::NoAnswer(None)), DEADLINE)
        );
        let gone = Error::Network("no route to host".into());
        let down = (0..looks).map(|_| Err(gone.clone()));
        assert_eq!(
            apply(down.collect()),
            (Ok(Outcome::NoAnswer(Some(gone))), DEADLINE)
        );
    }

    #[test]
    fn a_cancelled_request_says_whether_the_board_was_asked() {
        for (sleeps, sent, last) in [
            (0, false, "GET /versions"),
            (1, true, "POST /v1/update/apply"),
        ] {
            let fake = Fake::new(vec![
                reply(200, r#"{"versions":[1]}"#),
                status("a", &update("v0.1.3", None)),
                reply(202, "{}"),
            ]);
            let api = Api::connect(fake.clone()).unwrap();
            let sleeper = CountingSleeper::cancelled_after(sleeps);
            assert_eq!(
                request(&api, &sleeper, UpdateAction::Apply),
                Err(Error::Cancelled { sent })
            );
            assert_eq!(fake.requests().last().map(String::as_str), Some(last));
        }
    }

    #[test]
    fn a_refused_token_while_waiting_is_an_error_at_once() {
        assert_eq!(
            apply(vec![reply(401, "")]),
            (Err(Error::Unauthorized), POLL_INTERVAL)
        );
    }
}
