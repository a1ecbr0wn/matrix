//! Saving a configuration: fetch, change, validate, put, then wait for the board to come back.

use std::time::{Duration, Instant};

use serde_json::Value;

use crate::client::Api;
use crate::error::{Error, SaveError, Saved};

/// How long the board has to answer again after a save.
pub const WAIT: Duration = Duration::from_secs(30);
/// The longest one status request may take while waiting.
const REQUEST_LIMIT: Duration = Duration::from_secs(5);

/// Time, so that waits can be tested without waiting, and whether to stop waiting. `CancelToken` is one that can be
/// cancelled.
pub trait Sleeper: Send + Sync {
    /// Pause for `duration`.
    fn sleep(&self, duration: Duration);
    /// Time since the sleeper was made; only differences matter.
    fn now(&self) -> Duration;

    /// Whether the call that uses this should stop. Unless a type says otherwise, never.
    fn cancelled(&self) -> bool {
        false
    }
}

/// The real `Sleeper`: it sleeps the current thread and counts time from when it was made.
pub struct ThreadSleeper {
    start: Instant,
}

impl ThreadSleeper {
    /// A sleeper whose clock starts now.
    pub fn new() -> Self {
        ThreadSleeper {
            start: Instant::now(),
        }
    }
}

impl Default for ThreadSleeper {
    fn default() -> Self {
        Self::new()
    }
}

impl Sleeper for ThreadSleeper {
    fn sleep(&self, duration: Duration) {
        std::thread::sleep(duration);
    }

    fn now(&self) -> Duration {
        self.start.elapsed()
    }
}

/// What the board reports once it is back.
#[derive(Debug, Clone, PartialEq)]
pub struct Applied {
    pub config_state: String,
}

/// `Cancelled` when `sleeper` is; `sent` says whether the board had been sent the request that changes something.
pub(crate) fn refuse_cancelled(sleeper: &dyn Sleeper, sent: bool) -> Result<(), Error> {
    if sleeper.cancelled() {
        Err(Error::Cancelled { sent })
    } else {
        Ok(())
    }
}

/// Fetch the configuration, change the copy and submit it.
pub fn apply(
    api: &Api,
    sleeper: &dyn Sleeper,
    change: impl FnOnce(&mut Value) -> Result<(), Error>,
) -> Result<Applied, SaveError> {
    let fetch = || {
        refuse_cancelled(sleeper, false)?;
        let mut config = api.config()?;
        change(&mut config)?;
        Ok(config)
    };
    let config = fetch().map_err(SaveError::not_saved)?;
    submit(api, sleeper, &config)
}

/// `submit`, but only if the board still has the configuration `loaded`, as `Api::config` gave it; otherwise `Changed`.
///
/// This narrows the time in which another program's change can be lost, but does not close it, since the board cannot
/// make the check itself. A change to a secret alone is not seen, because the board masks it.
pub fn submit_if_unchanged(
    api: &Api,
    sleeper: &dyn Sleeper,
    loaded: &Value,
    config: &Value,
) -> Result<Applied, SaveError> {
    let check = || {
        refuse_cancelled(sleeper, false)?;
        if api.config()? == *loaded {
            Ok(())
        } else {
            Err(Error::Changed)
        }
    };
    check().map_err(SaveError::not_saved)?;
    submit(api, sleeper, config)
}

/// Validate `config` and, only if it is valid, put it and wait for the board to return. A failure says whether the board
/// has the configuration.
pub fn submit(api: &Api, sleeper: &dyn Sleeper, config: &Value) -> Result<Applied, SaveError> {
    let prepare = || {
        refuse_cancelled(sleeper, false)?;
        let errors = api.validate(config)?;
        if !errors.is_empty() {
            return Err(Error::Invalid(errors));
        }
        refuse_cancelled(sleeper, false)?;
        let before = api.status()?.boot;
        refuse_cancelled(sleeper, false)?;
        Ok(before)
    };
    let before = prepare().map_err(SaveError::not_saved)?;
    let put = api.put(config);
    // Fixed here, whatever the wait finds: a board that restarts after a lost request may have
    // done so for another reason.
    let saved = match &put {
        Ok(()) => Saved::Yes,
        // No answer, or a failure in the board that may have come after it wrote the file.
        Err(Error::Network(_) | Error::Http { status: 500.., .. }) => Saved::Unknown,
        Err(_) => Saved::No,
    };
    settle(
        api,
        sleeper,
        before,
        put,
        Error::Unconfirmed,
        Error::SavedTokenRejected,
    )
    .map_err(|error| SaveError { error, saved })
}

/// Wait for the board to restart after the request that came to `asked`, given its boot id from `before` the request.
///
/// A request that was a network error may still have been acted on (the board can restart before it answers), so the
/// board is given the chance to show a new boot before the failure is reported. `unconfirmed` is the error for a request
/// that was accepted by a board that gave no boot id, and `rejected` for a token the board no longer accepts.
pub(crate) fn settle(
    api: &Api,
    sleeper: &dyn Sleeper,
    before: Option<String>,
    asked: Result<(), Error>,
    unconfirmed: Error,
    rejected: Error,
) -> Result<Applied, Error> {
    match (asked, before) {
        (Ok(()), Some(boot)) => wait_for_board(api, sleeper, &boot, rejected),
        (Ok(()), None) => Err(unconfirmed),
        (Err(dropped @ Error::Network(_)), Some(boot)) => {
            match wait_for_board(api, sleeper, &boot, rejected) {
                Err(Error::Timeout(_)) => Err(dropped),
                other => other,
            }
        }
        (Err(error), _) => Err(error),
    }
}

/// Poll `/status` for up to `WAIT` until the board answers from a boot other than `before`, then report its
/// configuration state. A board on its fallback configuration gives `Fallback`, no new boot in time gives `Timeout`, and
/// a cancelled `sleeper` gives `Cancelled`. An answer with no boot id counts as a new boot. `rejected` is the error for
/// a token the board no longer accepts.
fn wait_for_board(
    api: &Api,
    sleeper: &dyn Sleeper,
    before: &str,
    rejected: Error,
) -> Result<Applied, Error> {
    let started = sleeper.now();
    let mut last_error = None;
    loop {
        refuse_cancelled(sleeper, true)?;
        let elapsed = sleeper.now().saturating_sub(started);
        let Some(remaining) = WAIT.checked_sub(elapsed).filter(|left| !left.is_zero()) else {
            return Err(Error::Timeout(last_error));
        };
        match api.status_within(remaining.min(REQUEST_LIMIT)) {
            Ok(status) if status.boot.as_deref() != Some(before) => {
                let state = match status.config_state {
                    Some(state) => state,
                    None => "unknown".to_string(),
                };
                if state == "fallback" {
                    return Err(Error::Fallback(status.config_error));
                }
                return Ok(Applied {
                    config_state: state,
                });
            }
            Ok(_) => {}
            Err(Error::Unauthorized) => return Err(rejected),
            Err(other) => last_error = Some(Box::new(other)),
        }
        sleeper.sleep(Duration::from_secs(1));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::client::Reply;
    use crate::testing::{CountingSleeper, Fake, reply};

    const VERSIONS: &str = r#"{"versions":[1]}"#;
    const CONFIG: &str = r#"{"display":{"brightness":0.5}}"#;
    const OK: &str = r#"{"valid":true}"#;

    fn status(boot: &str, state: &str) -> String {
        format!(r#"{{"boot":"{boot}","config_state":"{state}","config_error":"why"}}"#)
    }

    fn set_brightness(config: &mut Value) -> Result<(), Error> {
        config["display"]["brightness"] = 0.9.into();
        Ok(())
    }

    #[test]
    fn valid_change_puts_then_waits_for_a_new_boot() {
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, CONFIG),
            reply(200, OK),
            reply(200, &status("a", "ok")),
            reply(200, r#"{"applied":true,"reloading":true}"#),
            reply(200, &status("a", "ok")),
            Err(Error::Network("refused".into())),
            reply(200, &status("b", "ok")),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        let sleeper = CountingSleeper::default();
        let applied = apply(&api, &sleeper, set_brightness).unwrap();
        assert_eq!(applied.config_state, "ok");
        assert_eq!(sleeper.sleeps(), 2);
        assert_eq!(
            fake.requests(),
            [
                "GET /versions",
                "GET /v1/config",
                "POST /v1/config/validate",
                "GET /v1/status",
                "PUT /v1/config",
                "GET /v1/status",
                "GET /v1/status",
                "GET /v1/status"
            ]
        );
    }

    #[test]
    fn an_invalid_change_shows_the_errors_and_puts_nothing() {
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, CONFIG),
            reply(
                422,
                r#"{"errors":[{"path":"a.b","message":"bad"},{"path":"c","message":"worse"}]}"#,
            ),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        let error = apply(&api, &CountingSleeper::default(), set_brightness).unwrap_err();
        assert!(matches!(&error.error, Error::Invalid(e) if e.len() == 2));
        assert_eq!(error.saved, Saved::No);
        assert!(error.to_string().contains("a.b: bad"));
        assert!(!fake.requests().iter().any(|r| r.starts_with("PUT")));
    }

    #[test]
    fn a_fallback_is_a_failure_with_the_reason() {
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, OK),
            reply(200, &status("a", "ok")),
            reply(200, "{}"),
            reply(200, &status("b", "fallback")),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        let error = submit(&api, &CountingSleeper::default(), &Value::Null).unwrap_err();
        assert!(matches!(error.error, Error::Fallback(Some(ref why)) if why == "why"));
    }

    fn after_put(extra: Vec<Result<Reply, Error>>) -> Vec<Result<Reply, Error>> {
        let mut all = vec![
            reply(200, VERSIONS),
            reply(200, OK),
            reply(200, &status("a", "ok")),
            reply(200, "{}"),
        ];
        all.extend(extra);
        all
    }

    #[test]
    fn gives_up_after_thirty_seconds_and_names_the_last_error() {
        let fake = Fake::new(after_put(Vec::new()));
        let api = Api::connect(fake.clone()).unwrap();
        let sleeper = CountingSleeper::default();
        let error = submit(&api, &sleeper, &Value::Null).unwrap_err();
        assert!(
            matches!(&error.error, Error::Timeout(Some(last)) if last.to_string().contains("no more scripted replies"))
        );
        assert_eq!(sleeper.now(), WAIT);
        assert!(error.to_string().contains("30 seconds"));
    }

    #[test]
    fn the_same_boot_for_thirty_seconds_is_a_timeout() {
        let same: Vec<_> = (0..40).map(|_| reply(200, &status("a", "ok"))).collect();
        let fake = Fake::new(after_put(same));
        let api = Api::connect(fake.clone()).unwrap();
        let error = submit(&api, &CountingSleeper::default(), &Value::Null).unwrap_err();
        assert!(matches!(error.error, Error::Timeout(None)));
    }

    #[test]
    fn no_boot_id_before_the_save_means_the_reload_is_unconfirmed() {
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, OK),
            reply(200, r#"{"config_state":"ok"}"#),
            reply(200, "{}"),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        let error = submit(&api, &CountingSleeper::default(), &Value::Null).unwrap_err();
        assert!(matches!(error.error, Error::Unconfirmed));
        assert!(error.to_string().contains("could not be confirmed"));
    }

    #[test]
    fn a_401_after_the_save_says_it_was_saved() {
        let fake = Fake::new(after_put(vec![reply(401, "")]));
        let api = Api::connect(fake.clone()).unwrap();
        let error = submit(&api, &CountingSleeper::default(), &Value::Null).unwrap_err();
        assert!(matches!(error.error, Error::SavedTokenRejected));
        assert!(
            error.to_string().contains("saved") && error.to_string().contains("control_api.token")
        );
    }

    #[test]
    fn a_dropped_put_that_was_applied_counts_as_applied() {
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, OK),
            reply(200, &status("a", "ok")),
            Err(Error::Network("connection reset".into())),
            reply(200, &status("b", "ok")),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        assert_eq!(
            submit(&api, &CountingSleeper::default(), &Value::Null)
                .unwrap()
                .config_state,
            "ok"
        );
    }

    #[test]
    fn a_dropped_put_that_was_not_applied_is_the_network_error() {
        let same: Vec<_> = (0..40).map(|_| reply(200, &status("a", "ok"))).collect();
        let mut replies = vec![
            reply(200, VERSIONS),
            reply(200, OK),
            reply(200, &status("a", "ok")),
            Err(Error::Network("connection reset".into())),
        ];
        replies.extend(same);
        let fake = Fake::new(replies);
        let api = Api::connect(fake.clone()).unwrap();
        let error = submit(&api, &CountingSleeper::default(), &Value::Null).unwrap_err();
        assert!(matches!(error.error, Error::Network(ref why) if why == "connection reset"));
    }

    /// Save to a board in boot `a` that gives `replies` from the PUT on. Returns the error and whether it was saved.
    fn failed_save(
        sleeper: &dyn Sleeper,
        replies: Vec<Result<Reply, Error>>,
    ) -> (Error, Saved, Vec<String>) {
        let mut all = vec![
            reply(200, VERSIONS),
            reply(200, OK),
            reply(200, &status("a", "ok")),
        ];
        all.extend(replies);
        let fake = Fake::new(all);
        let api = Api::connect(fake.clone()).unwrap();
        let failure = submit(&api, sleeper, &Value::Null).unwrap_err();
        (failure.error, failure.saved, fake.requests())
    }

    #[test]
    fn a_failed_save_says_whether_the_board_has_the_configuration() {
        let dropped = || Err(Error::Network("reset".into()));
        let saved = |replies| failed_save(&CountingSleeper::default(), replies).1;
        // Refused.
        for status in [401, 404, 409] {
            assert_eq!(saved(vec![reply(status, "")]), Saved::No);
        }
        assert_eq!(saved(vec![reply(422, r#"{"errors":[]}"#)]), Saved::No);
        // Taken, then trouble.
        assert_eq!(saved(vec![reply(200, "{}")]), Saved::Yes);
        assert_eq!(saved(vec![reply(200, "{}"), reply(401, "")]), Saved::Yes);
        assert_eq!(
            saved(vec![reply(200, "{}"), reply(200, &status("b", "fallback"))]),
            Saved::Yes
        );
        // The answer was lost, and a restart does not prove that the request arrived.
        assert_eq!(saved(vec![dropped(), reply(401, "")]), Saved::Unknown);
        assert_eq!(
            saved(vec![dropped(), reply(200, &status("b", "fallback"))]),
            Saved::Unknown
        );
        // Nothing tells.
        assert_eq!(saved(vec![dropped()]), Saved::Unknown);
        assert_eq!(saved(vec![reply(500, "")]), Saved::Unknown);
    }

    #[test]
    fn a_save_with_no_boot_id_is_saved_only_if_the_board_said_so() {
        let saved = |put| {
            let fake = Fake::new(vec![
                reply(200, VERSIONS),
                reply(200, OK),
                reply(200, "{}"),
                put,
            ]);
            let api = Api::connect(fake).unwrap();
            submit(&api, &CountingSleeper::default(), &Value::Null)
                .unwrap_err()
                .saved
        };
        assert_eq!(saved(reply(200, "{}")), Saved::Yes);
        assert_eq!(saved(Err(Error::Network("reset".into()))), Saved::Unknown);
    }

    #[test]
    fn a_save_cancelled_before_it_starts_sends_nothing() {
        let fake = Fake::new(vec![reply(200, VERSIONS)]);
        let api = Api::connect(fake.clone()).unwrap();
        let sleeper = CountingSleeper::cancelled_after(0);
        let cancelled = Err(SaveError {
            error: Error::Cancelled { sent: false },
            saved: Saved::No,
        });
        let config = Value::Null;
        assert_eq!(submit(&api, &sleeper, &config), cancelled);
        assert_eq!(apply(&api, &sleeper, set_brightness), cancelled);
        assert_eq!(
            submit_if_unchanged(&api, &sleeper, &config, &config),
            cancelled
        );
        assert_eq!(fake.requests(), ["GET /versions"]);
    }

    /// A `Sleeper` that is cancelled from the `n`th time it is asked, for cancelling between requests.
    struct CancelledFrom {
        n: u32,
        asked: std::sync::atomic::AtomicU32,
    }

    impl Sleeper for CancelledFrom {
        fn sleep(&self, _: Duration) {}
        fn now(&self) -> Duration {
            Duration::ZERO
        }
        fn cancelled(&self) -> bool {
            self.asked.fetch_add(1, std::sync::atomic::Ordering::SeqCst) + 1 >= self.n
        }
    }

    #[test]
    fn a_save_cancelled_while_it_is_checked_is_not_put() {
        for (n, last) in [(2, "POST /v1/config/validate"), (3, "GET /v1/status")] {
            let sleeper = CancelledFrom { n, asked: 0.into() };
            let (error, saved, requests) = failed_save(&sleeper, vec![]);
            assert_eq!(
                (error, saved),
                (Error::Cancelled { sent: false }, Saved::No)
            );
            assert_eq!(requests.last().map(String::as_str), Some(last));
        }
    }

    #[test]
    fn a_save_cancelled_while_waiting_was_sent_and_may_be_saved() {
        let same = || reply(200, &status("a", "ok"));
        let cancelled = |put| {
            let sleeper = CountingSleeper::cancelled_after(1);
            let (error, saved, requests) =
                failed_save(&sleeper, vec![put, same(), reply(200, &status("b", "ok"))]);
            assert_eq!(error, Error::Cancelled { sent: true });
            // The versions, the check, the status, the PUT and one look, but no second.
            assert_eq!(requests.len(), 5);
            saved
        };
        assert_eq!(cancelled(reply(200, "{}")), Saved::Yes);
        assert_eq!(
            cancelled(Err(Error::Network("reset".into()))),
            Saved::Unknown
        );
    }

    #[test]
    fn a_configuration_that_changed_on_the_board_is_not_replaced() {
        let loaded: Value = serde_json::from_str(CONFIG).unwrap();
        let mut config = loaded.clone();
        set_brightness(&mut config).unwrap();
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, r#"{"display":{"brightness":0.7}}"#),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        assert_eq!(
            submit_if_unchanged(&api, &CountingSleeper::default(), &loaded, &config),
            Err(SaveError {
                error: Error::Changed,
                saved: Saved::No
            })
        );
        assert_eq!(fake.requests(), ["GET /versions", "GET /v1/config"]);
    }

    #[test]
    fn a_configuration_that_did_not_change_is_replaced() {
        // The order of the keys and the spacing are not a change.
        let loaded: Value = serde_json::from_str(r#"{"a":1,"b":{"c":2.50}}"#).unwrap();
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, r#"{ "b": {"c": 2.5}, "a": 1 }"#),
            reply(200, OK),
            reply(200, &status("a", "ok")),
            reply(200, "{}"),
            reply(200, &status("b", "ok")),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        assert_eq!(
            submit_if_unchanged(&api, &CountingSleeper::default(), &loaded, &Value::Null),
            Ok(Applied {
                config_state: "ok".into()
            })
        );
        assert_eq!(fake.requests()[4], "PUT /v1/config");
    }
}
