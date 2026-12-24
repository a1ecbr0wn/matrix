//! Restarting the board, and waiting for it to come back.

use crate::client::Api;
use crate::error::Error;
use crate::save::{Applied, Sleeper, refuse_cancelled, settle};

/// Ask the board to reload, which starts its program again, and wait for it to return. The errors are those of
/// `restart`.
pub fn reload(api: &Api, sleeper: &dyn Sleeper) -> Result<Applied, Error> {
    restart(api, sleeper, Api::reload)
}

/// Ask the board to reboot, a full reset, and wait for it to return. The errors are those of `restart`.
pub fn reboot(api: &Api, sleeper: &dyn Sleeper) -> Result<Applied, Error> {
    restart(api, sleeper, Api::reboot)
}

/// Make the request `ask`, then wait for the board at `api` to answer from a new boot. Returns the state of the
/// configuration it came back with.
///
/// The board reads its configuration as it starts, so it can come back on its fallback (`Fallback`) or with another
/// token (`Unauthorized`). `RestartUnconfirmed` means the board took the request but gave no boot id to tell a new boot
/// by, `Timeout` that it did not return in time, and `Cancelled` says whether it had been asked.
fn restart(
    api: &Api,
    sleeper: &dyn Sleeper,
    ask: impl FnOnce(&Api) -> Result<(), Error>,
) -> Result<Applied, Error> {
    refuse_cancelled(sleeper, false)?;
    let before = api.status()?.boot;
    refuse_cancelled(sleeper, false)?;
    let asked = ask(api);
    settle(
        api,
        sleeper,
        before,
        asked,
        Error::RestartUnconfirmed,
        Error::Unauthorized,
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::client::Reply;
    use crate::save::WAIT;
    use crate::testing::{CountingSleeper, Fake, reply};

    /// The board's status answer for boot `boot`.
    fn status(boot: &str) -> Result<Reply, Error> {
        reply(
            200,
            &format!(r#"{{"boot":"{boot}","config_state":"ok","config_error":"why"}}"#),
        )
    }

    /// Restart a board with `restart`, when it gives `replies` after agreeing the version. Returns the result, the
    /// requests after that one, and how many times it slept.
    fn run(
        restart: fn(&Api, &dyn Sleeper) -> Result<Applied, Error>,
        sleeper: &CountingSleeper,
        replies: Vec<Result<Reply, Error>>,
    ) -> (Result<Applied, Error>, Vec<String>) {
        let mut all = vec![reply(200, r#"{"versions":[1]}"#)];
        all.extend(replies);
        let fake = Fake::new(all);
        let api = Api::connect(fake.clone()).unwrap();
        let result = restart(&api, sleeper);
        (result, fake.requests().split_off(1))
    }

    fn back() -> Result<Applied, Error> {
        Ok(Applied {
            config_state: "ok".into(),
        })
    }

    fn refused() -> Error {
        Error::Network("refused".into())
    }

    #[test]
    fn a_reload_or_reboot_waits_for_a_new_boot() {
        for (restart, path) in [
            (reload as fn(&Api, &dyn Sleeper) -> _, "/v1/reload"),
            (reboot, "/v1/reboot"),
        ] {
            let (result, requests) = run(
                restart,
                &CountingSleeper::default(),
                vec![
                    status("a"),
                    reply(202, "{}"),
                    status("a"),
                    Err(refused()),
                    status("b"),
                ],
            );
            assert_eq!(result, back());
            assert_eq!(requests[..2], ["GET /v1/status", &format!("POST {path}")]);
            assert_eq!(requests.len(), 5);
        }
    }

    #[test]
    fn a_dropped_request_counts_only_if_the_board_restarts() {
        let dropped = || vec![status("a"), Err(Error::Network("reset".into()))];
        let sleeper = CountingSleeper::default();
        let mut restarted = dropped();
        restarted.push(status("b"));
        assert_eq!(run(reload, &sleeper, restarted).0, back());

        let mut stayed = dropped();
        stayed.extend((0..WAIT.as_secs()).map(|_| status("a")));
        assert_eq!(
            run(reload, &sleeper, stayed).0,
            Err(Error::Network("reset".into()))
        );
    }

    #[test]
    fn what_can_go_wrong_after_the_request_is_told_apart() {
        let after = |answer: Result<Reply, Error>| {
            let replies = vec![status("a"), reply(202, "{}"), answer];
            run(reload, &CountingSleeper::default(), replies).0
        };
        assert_eq!(after(reply(401, "")), Err(Error::Unauthorized));
        assert_eq!(
            after(reply(
                200,
                r#"{"boot":"b","config_state":"fallback","config_error":"why"}"#
            )),
            Err(Error::Fallback(Some("why".into())))
        );
        // The script has run out, so every later look finds no board.
        assert!(matches!(
            after(Err(refused())),
            Err(Error::Timeout(Some(_)))
        ));
    }

    #[test]
    fn a_board_with_no_boot_id_is_restarted_but_not_confirmed() {
        let (result, requests) = run(
            reload,
            &CountingSleeper::default(),
            vec![reply(200, "{}"), reply(202, "{}")],
        );
        assert_eq!(result, Err(Error::RestartUnconfirmed));
        assert_eq!(requests, ["GET /v1/status", "POST /v1/reload"]);
    }

    #[test]
    fn a_refused_request_is_not_waited_for() {
        let sleeper = CountingSleeper::default();
        let (result, _) = run(reboot, &sleeper, vec![status("a"), reply(500, "")]);
        assert!(matches!(result, Err(Error::Http { status: 500, .. })));
        assert_eq!(sleeper.sleeps(), 0);
    }

    #[test]
    fn a_cancelled_restart_says_whether_the_board_was_asked() {
        let (result, requests) = run(reload, &CountingSleeper::cancelled_after(0), vec![]);
        assert_eq!(result, Err(Error::Cancelled { sent: false }));
        assert!(requests.is_empty());

        let (result, requests) = run(
            reload,
            &CountingSleeper::cancelled_after(1),
            vec![status("a"), reply(202, "{}"), status("a"), status("b")],
        );
        assert_eq!(result, Err(Error::Cancelled { sent: true }));
        assert_eq!(requests.len(), 3);
    }
}
