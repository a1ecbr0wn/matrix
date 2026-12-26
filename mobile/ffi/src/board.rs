//! The connection to a board, and the objects its calls use.

use std::sync::{Arc, Mutex};

use matrix_core::cancel::{self, lock};
use matrix_core::client::{Api, LogPage, Status, Transport, UpdateAction, UreqTransport};
use matrix_core::save::Sleeper;
use matrix_core::{log, restart, save, update};

use crate::draft::ConfigDraft;
use crate::error::{BoardError, SaveError};
use crate::types::{ApiError, LogEvent, UpdateOutcome};

/// Ends one call early, from another thread. A request the board has been sent stays sent. A token stays cancelled, so
/// each call needs its own.
#[derive(uniffi::Object)]
pub struct CancelToken {
    inner: cancel::CancelToken,
}

impl CancelToken {
    /// The token as what `matrix-core` waits with.
    fn sleeper(&self) -> &dyn Sleeper {
        &self.inner
    }
}

#[uniffi::export]
impl CancelToken {
    /// A token that is not cancelled. Make it just before the call that uses it.
    #[uniffi::constructor]
    #[allow(clippy::new_without_default)] // Only Swift and Kotlin make one.
    pub fn new() -> Self {
        CancelToken {
            inner: cancel::CancelToken::new(),
        }
    }

    /// End the call that uses this token. Doing it again changes nothing.
    pub fn cancel(&self) {
        self.inner.cancel();
    }
}

/// A connection to one board. Threads can share it.
#[derive(uniffi::Object)]
pub struct BoardClient {
    api: Arc<Api>,
}

impl BoardClient {
    /// A connection over `transport`.
    fn over(transport: Arc<dyn Transport>) -> Result<Self, BoardError> {
        Ok(BoardClient {
            api: Arc::new(Api::connect(transport)?),
        })
    }

    /// Ask the board to do `action` and wait for what comes of it.
    fn update(
        &self,
        action: UpdateAction,
        cancel: &CancelToken,
    ) -> Result<UpdateOutcome, BoardError> {
        Ok(update::request(&self.api, cancel.sleeper(), action)?.into())
    }
}

#[uniffi::export]
impl BoardClient {
    /// Connect to the board at `url`, such as `http://matrix-display.local:5000`, with its control API `token`, and
    /// agree on an API version. Space around either, as pasting can leave, is ignored.
    #[uniffi::constructor]
    pub fn connect(url: &str, token: &str) -> Result<Self, BoardError> {
        Self::over(Arc::new(UreqTransport::new(url.trim(), token.trim())))
    }

    /// The board's state.
    pub fn status(&self) -> Result<Status, BoardError> {
        Ok(self.api.status()?)
    }

    /// A draft of the configuration the board has now.
    pub fn load_draft(&self) -> Result<ConfigDraft, BoardError> {
        Ok(ConfigDraft::new(self.api.config()?))
    }

    /// The problems the board finds in `draft`; empty when it is valid. Nothing is saved.
    pub fn check_draft(&self, draft: &ConfigDraft) -> Result<Vec<ApiError>, BoardError> {
        Ok(self.api.validate(&draft.config())?)
    }

    /// Check `draft`, save it if the board still has the configuration it was loaded from, and wait for the board to
    /// come back. Returns the state of the configuration it came back with. Load a new draft to change it again.
    pub fn save_draft(
        &self,
        draft: &ConfigDraft,
        cancel: &CancelToken,
    ) -> Result<String, SaveError> {
        let applied = save::submit_if_unchanged(
            &self.api,
            cancel.sleeper(),
            draft.loaded(),
            &draft.config(),
        )?;
        Ok(applied.config_state)
    }

    /// Start the board's program again and wait for it to come back. Returns the state of its configuration.
    pub fn reload(&self, cancel: &CancelToken) -> Result<String, BoardError> {
        Ok(restart::reload(&self.api, cancel.sleeper())?.config_state)
    }

    /// Reset the board and wait for it to come back. Returns the state of its configuration.
    pub fn reboot(&self, cancel: &CancelToken) -> Result<String, BoardError> {
        Ok(restart::reboot(&self.api, cancel.sleeper())?.config_state)
    }

    /// Ask the board to look for a newer release, and wait for what it finds. Nothing is installed.
    pub fn check_for_update(&self, cancel: &CancelToken) -> Result<UpdateOutcome, BoardError> {
        self.update(UpdateAction::Check, cancel)
    }

    /// Ask the board to install the latest release now, and wait for what comes of it.
    pub fn apply_update(&self, cancel: &CancelToken) -> Result<UpdateOutcome, BoardError> {
        self.update(UpdateAction::Apply, cancel)
    }

    /// Read the last `lines` lines of the board's log, and get a follower for those after them.
    pub fn follow_log(&self, lines: u64) -> Result<LogStart, BoardError> {
        let (follower, page) = log::LogFollower::start(&self.api, lines)?;
        Ok(LogStart {
            page,
            follower: Arc::new(LogFollower {
                api: Arc::clone(&self.api),
                inner: Mutex::new(follower),
            }),
        })
    }
}

/// The end of the log so far, and what follows it from there.
#[derive(uniffi::Record)]
pub struct LogStart {
    pub page: LogPage,
    pub follower: Arc<LogFollower>,
}

/// A place in the board's log. The app decides when to look again, and stops by not looking.
#[derive(uniffi::Object)]
pub struct LogFollower {
    api: Arc<Api>,
    inner: Mutex<log::LogFollower>,
}

#[uniffi::export]
impl LogFollower {
    /// Ask the board once for what came after the last look. A board that cannot be reached is a `NoAnswer`, and any
    /// other failure an error. A second look at the same time waits for the first to finish, so start the next one when
    /// this returns and not on a timer.
    pub fn poll(&self) -> Result<LogEvent, BoardError> {
        Ok(lock(&self.inner).poll(&self.api)?.into())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use matrix_core::client::{LogLine, Reply};
    use matrix_core::error::{Error, Saved};
    use matrix_core::testing::{Fake, reply};

    const CONFIG: &str = r#"{"display":{"brightness":0.5}}"#;

    /// A connected client whose board gives `replies`, and the board.
    fn client(replies: Vec<Result<Reply, Error>>) -> (BoardClient, Arc<Fake>) {
        let mut all = vec![reply(200, r#"{"versions":[1]}"#)];
        all.extend(replies);
        let fake = Fake::new(all);
        (BoardClient::over(fake.clone()).unwrap(), fake)
    }

    /// A status answer from `boot`, whose updater last looked at `checked`.
    fn status(boot: &str, checked: &str) -> Result<Reply, Error> {
        reply(
            200,
            &format!(
                r#"{{"boot":"{boot}","config_state":"ok","update":{{"version":"v1.0.0","checked":"{checked}"}}}}"#
            ),
        )
    }

    #[test]
    fn a_refused_token_and_an_unreachable_board_are_told_apart() {
        let connect = |answer| BoardClient::over(Fake::new(vec![answer])).err();
        assert_eq!(connect(reply(401, "")), Some(BoardError::Unauthorized));
        assert_eq!(
            connect(Err(Error::Network("no route".into()))),
            Some(BoardError::Network {
                detail: "no route".into()
            })
        );
    }

    #[test]
    fn a_draft_is_checked_against_the_board_then_saved() {
        let (client, fake) = client(vec![
            reply(200, CONFIG),
            reply(200, CONFIG),
            reply(200, r#"{"valid":true}"#),
            status("a", ""),
            reply(200, "{}"),
            status("b", ""),
        ]);
        let draft = client.load_draft().unwrap();
        draft.set("display.brightness", "0.2").unwrap();
        assert_eq!(
            client.save_draft(&draft, &CancelToken::new()),
            Ok("ok".to_string())
        );
        assert_eq!(
            fake.requests()[1..],
            [
                "GET /v1/config",
                "GET /v1/config",
                "POST /v1/config/validate",
                "GET /v1/status",
                "PUT /v1/config",
                "GET /v1/status"
            ]
        );
    }

    #[test]
    fn a_configuration_that_changed_on_the_board_is_not_saved_over() {
        let (client, _) = client(vec![reply(200, CONFIG), reply(200, "{}")]);
        let draft = client.load_draft().unwrap();
        assert_eq!(
            client.save_draft(&draft, &CancelToken::new()),
            Err(SaveError::Failed {
                reason: BoardError::Changed,
                saved: Saved::No
            })
        );
    }

    #[test]
    fn problems_in_a_draft_come_with_their_paths() {
        let (client, _) = client(vec![
            reply(200, CONFIG),
            reply(422, r#"{"errors":[{"path":"a.b","message":"bad"}]}"#),
        ]);
        let draft = client.load_draft().unwrap();
        assert_eq!(
            client.check_draft(&draft),
            Ok(vec![ApiError {
                path: "a.b".into(),
                message: "bad".into()
            }])
        );
    }

    #[test]
    fn a_cancelled_token_stops_a_call_before_it_asks_for_anything() {
        let (client, fake) = client(vec![]);
        let token = CancelToken::new();
        token.cancel();
        let cancelled = BoardError::Cancelled { sent: false };
        assert_eq!(client.reload(&token), Err(cancelled.clone()));
        assert_eq!(client.reboot(&token), Err(cancelled.clone()));
        assert_eq!(client.check_for_update(&token), Err(cancelled.clone()));
        assert_eq!(client.apply_update(&token), Err(cancelled));
        assert_eq!(fake.requests(), ["GET /versions"]);
    }

    #[test]
    fn a_reload_a_reboot_and_the_updates_each_make_their_own_request() {
        let token = CancelToken::new;
        let asked = |call: &dyn Fn(&BoardClient), after| {
            let (client, fake) = client(vec![status("a", ""), reply(202, "{}"), after]);
            call(&client);
            fake.requests()[2].clone()
        };
        let back = || status("b", "");
        let checked = || status("a", "now");
        assert_eq!(
            asked(&|c| assert_eq!(c.reload(&token()), Ok("ok".into())), back()),
            "POST /v1/reload"
        );
        assert_eq!(
            asked(&|c| assert_eq!(c.reboot(&token()), Ok("ok".into())), back()),
            "POST /v1/reboot"
        );
        let finished = |outcome| matches!(outcome, Ok(UpdateOutcome::Finished { .. }));
        assert_eq!(
            asked(
                &|c| assert!(finished(c.check_for_update(&token()))),
                checked()
            ),
            "POST /v1/update/check"
        );
        assert_eq!(
            asked(&|c| assert!(finished(c.apply_update(&token()))), checked()),
            "POST /v1/update/apply"
        );
    }

    #[test]
    fn the_log_is_followed_from_the_lines_it_starts_with() {
        let page = |boot: &str, next| {
            reply(
                200,
                &format!(
                    r#"{{"boot":"{boot}","next":{next},"dropped":0,"lines":[{{"seq":0,"t":1,"text":"hi"}}]}}"#
                ),
            )
        };
        let (client, _) = client(vec![page("a", 1), page("a", 2), page("b", 1)]);
        let start = client.follow_log(1).unwrap();
        assert_eq!(
            start.page.lines,
            [LogLine {
                seq: 0,
                t: 1,
                text: "hi".into()
            }]
        );
        let follower = start.follower;
        assert!(matches!(follower.poll(), Ok(LogEvent::Lines { page }) if page.next == 2));
        assert_eq!(follower.poll(), Ok(LogEvent::Restarted));
        assert!(matches!(follower.poll(), Ok(LogEvent::NoAnswer { .. })));
    }

    /// The compiler refuses this if a type cannot be shared between threads.
    #[test]
    fn the_objects_can_be_shared_between_threads() {
        fn shared<T: Send + Sync>() {}
        shared::<BoardClient>();
        shared::<ConfigDraft>();
        shared::<LogFollower>();
        shared::<CancelToken>();
    }
}
