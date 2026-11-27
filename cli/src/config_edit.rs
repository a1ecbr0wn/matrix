//! Changing the configuration: fetch, change, validate, put, then wait for the board to come back.

use std::time::{Duration, Instant};

use serde_json::Value;

use crate::client::{Api, Error};

/// How long the board has to answer again after a save.
pub const WAIT: Duration = Duration::from_secs(30);
/// The longest one status request may take while waiting.
const REQUEST_LIMIT: Duration = Duration::from_secs(5);

/// Time, so that waits can be tested without waiting.
pub trait Sleeper {
    /// Pause for `duration`.
    fn sleep(&self, duration: Duration);
    /// Time since the sleeper was made; only differences matter.
    fn now(&self) -> Duration;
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

/// Lets the owner change text in an editor.
pub trait Editor {
    /// Let the owner change `text`, and return the text as they left it.
    fn edit(&self, text: &str) -> Result<String, Error>;
}

/// Edits text in `$VISUAL`, else `$EDITOR`, else an editor the `edit` crate finds for the platform, on a temporary
/// `.json` file.
pub struct EnvEditor;

impl Editor for EnvEditor {
    /// Open `text` in the user's editor and return what it holds afterwards. The editor is `$VISUAL`, else `$EDITOR`
    /// (arguments allowed, as in `code -w`), else one the `edit` crate finds for the platform, such as `notepad` on
    /// Windows; no shell is involved.
    fn edit(&self, text: &str) -> Result<String, Error> {
        let mut builder = tempfile::Builder::new();
        builder.suffix(".json");
        edit::edit_with_builder(text, &builder)
            .map_err(|e| Error::User(format!("editing failed: {e}")))
    }
}

/// What the board reports once it is back.
#[derive(Debug, PartialEq)]
pub struct Applied {
    pub config_state: String,
}

/// Fetch the configuration, change the copy and submit it.
pub fn apply(
    api: &Api,
    sleeper: &dyn Sleeper,
    change: impl FnOnce(&mut Value) -> Result<(), Error>,
) -> Result<Applied, Error> {
    let mut config = api.config()?;
    change(&mut config)?;
    submit(api, sleeper, &config)
}

/// Validate `config` and, only if it is valid, put it and wait for the board to return.
///
/// A failed PUT that was a network error may still have been applied (the board can reload before it answers), so
/// the board is given the chance to show a new boot before the failure is reported.
pub fn submit(api: &Api, sleeper: &dyn Sleeper, config: &Value) -> Result<Applied, Error> {
    let errors = api.validate(config)?;
    if !errors.is_empty() {
        return Err(Error::Invalid(errors));
    }
    let before = api.status()?.boot;
    match api.put(config) {
        Ok(()) => match before {
            Some(boot) => wait_for_board(api, sleeper, &boot, Error::SavedTokenRejected),
            None => Err(Error::Unconfirmed),
        },
        Err(Error::Network(why)) => {
            let Some(boot) = before else {
                return Err(Error::Network(why));
            };
            match wait_for_board(api, sleeper, &boot, Error::SavedTokenRejected) {
                Err(Error::Timeout(_)) => Err(Error::Network(why)),
                other => other,
            }
        }
        Err(other) => Err(other),
    }
}

/// Poll `/status` for up to `WAIT` until the board answers from a boot other than `before`, then report its
/// configuration state. `rejected` is the error for a token the board no longer accepts.
fn wait_for_board(
    api: &Api,
    sleeper: &dyn Sleeper,
    before: &str,
    rejected: Error,
) -> Result<Applied, Error> {
    let started = sleeper.now();
    let mut last_error = None;
    loop {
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
            Err(other) => last_error = Some(other.to_string()),
        }
        sleeper.sleep(Duration::from_secs(1));
    }
}

/// The configuration as text for editing and pulling.
pub fn to_text(config: &Value) -> Result<String, Error> {
    let mut text = serde_json::to_string_pretty(config)
        .map_err(|e| Error::User(format!("cannot format the configuration: {e}")))?;
    text.push('\n');
    Ok(text)
}

/// Open the configuration in the editor and submit it if it changed (whitespace alone is not a change).
pub fn edit(
    api: &Api,
    sleeper: &dyn Sleeper,
    editor: &dyn Editor,
) -> Result<Option<Applied>, Error> {
    let current = api.config()?;
    let edited = editor.edit(&to_text(&current)?)?;
    let config: Value = serde_json::from_str(&edited)
        .map_err(|e| Error::User(format!("the edited configuration is not valid JSON: {e}")))?;
    if config == current {
        return Ok(None);
    }
    submit(api, sleeper, &config).map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::{Fake, reply};
    use std::cell::Cell;

    /// A clock that only moves when it sleeps.
    struct CountingSleeper {
        sleeps: Cell<u32>,
        elapsed: Cell<Duration>,
    }
    impl CountingSleeper {
        fn new() -> Self {
            CountingSleeper {
                sleeps: Cell::new(0),
                elapsed: Cell::new(Duration::ZERO),
            }
        }
    }
    impl Sleeper for CountingSleeper {
        fn sleep(&self, d: Duration) {
            self.sleeps.set(self.sleeps.get() + 1);
            self.elapsed.set(self.elapsed.get() + d);
        }
        fn now(&self) -> Duration {
            self.elapsed.get()
        }
    }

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
        let api = Api::connect(&fake).unwrap();
        let sleeper = CountingSleeper::new();
        let applied = apply(&api, &sleeper, set_brightness).unwrap();
        assert_eq!(applied.config_state, "ok");
        assert_eq!(sleeper.sleeps.get(), 2);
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
        let api = Api::connect(&fake).unwrap();
        let error = apply(&api, &CountingSleeper::new(), set_brightness).unwrap_err();
        assert!(matches!(&error, Error::Invalid(e) if e.len() == 2));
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
        let api = Api::connect(&fake).unwrap();
        let error = submit(&api, &CountingSleeper::new(), &Value::Null).unwrap_err();
        assert!(matches!(error, Error::Fallback(Some(ref why)) if why == "why"));
    }

    fn after_put(
        extra: Vec<Result<crate::client::Reply, Error>>,
    ) -> Vec<Result<crate::client::Reply, Error>> {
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
        let api = Api::connect(&fake).unwrap();
        let sleeper = CountingSleeper::new();
        let error = submit(&api, &sleeper, &Value::Null).unwrap_err();
        assert!(
            matches!(&error, Error::Timeout(Some(last)) if last.contains("no more scripted replies"))
        );
        assert_eq!(sleeper.now(), WAIT);
        assert!(error.to_string().contains("30 seconds"));
    }

    #[test]
    fn the_same_boot_for_thirty_seconds_is_a_timeout() {
        let same: Vec<_> = (0..40).map(|_| reply(200, &status("a", "ok"))).collect();
        let fake = Fake::new(after_put(same));
        let api = Api::connect(&fake).unwrap();
        let error = submit(&api, &CountingSleeper::new(), &Value::Null).unwrap_err();
        assert!(matches!(error, Error::Timeout(None)));
    }

    #[test]
    fn no_boot_id_before_the_save_means_the_reload_is_unconfirmed() {
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, OK),
            reply(200, r#"{"config_state":"ok"}"#),
            reply(200, "{}"),
        ]);
        let api = Api::connect(&fake).unwrap();
        let error = submit(&api, &CountingSleeper::new(), &Value::Null).unwrap_err();
        assert!(matches!(error, Error::Unconfirmed));
        assert!(error.to_string().contains("could not be confirmed"));
    }

    #[test]
    fn a_401_after_the_save_says_it_was_saved() {
        let fake = Fake::new(after_put(vec![reply(401, "")]));
        let api = Api::connect(&fake).unwrap();
        let error = submit(&api, &CountingSleeper::new(), &Value::Null).unwrap_err();
        assert!(matches!(error, Error::SavedTokenRejected));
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
        let api = Api::connect(&fake).unwrap();
        assert_eq!(
            submit(&api, &CountingSleeper::new(), &Value::Null)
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
        let api = Api::connect(&fake).unwrap();
        let error = submit(&api, &CountingSleeper::new(), &Value::Null).unwrap_err();
        assert!(matches!(error, Error::Network(ref why) if why == "connection reset"));
    }

    struct FakeEditor(String);
    impl Editor for FakeEditor {
        fn edit(&self, _: &str) -> Result<String, Error> {
            Ok(self.0.clone())
        }
    }

    #[test]
    fn an_unchanged_or_whitespace_only_edit_does_nothing_and_bad_json_is_refused() {
        let text = to_text(&serde_json::from_str(CONFIG).unwrap()).unwrap();
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, CONFIG),
            reply(200, CONFIG),
            reply(200, CONFIG),
        ]);
        let api = Api::connect(&fake).unwrap();
        let sleeper = CountingSleeper::new();
        assert_eq!(edit(&api, &sleeper, &FakeEditor(text)).unwrap(), None);
        let spaced = "  {\"display\":   {\"brightness\": 0.5}}\n\n".to_string();
        assert_eq!(edit(&api, &sleeper, &FakeEditor(spaced)).unwrap(), None);
        let error = edit(&api, &sleeper, &FakeEditor("{".into())).unwrap_err();
        assert!(matches!(error, Error::User(_)));
        assert_eq!(fake.requests().len(), 4);
    }
}
