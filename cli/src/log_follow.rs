//! `log show` and `log follow`.

use std::io::Write;
use std::time::Duration;

use matrix_core::client::{Api, LogPage};
use matrix_core::log::{LogEvent, LogFollower};
use matrix_core::save::Sleeper;

use crate::error::Error;
use crate::output::{event, log_lines};

/// The write error that ends a command, as the tool reports it.
fn write_error(e: std::io::Error) -> Error {
    Error::User(format!("cannot write output: {e}"))
}

/// Print the last `n` lines once, as text or as JSON lines.
pub fn show(api: &Api, n: u64, json: bool, out: &mut dyn Write) -> Result<(), Error> {
    let page = api.log(None, Some(n))?;
    log_lines(out, &page, json).map_err(write_error)
}

/// Print `page`, with a marker first when lines were missed before it.
fn emit(out: &mut dyn Write, page: &LogPage, json: bool) -> Result<(), Error> {
    if page.dropped > 0 {
        event(
            out,
            &format!("-- {} lines missed --", page.dropped),
            json,
            "missed",
            page.dropped,
        )
        .map_err(write_error)?;
    }
    log_lines(out, page, json).map_err(write_error)?;
    out.flush().map_err(write_error)
}

/// Print the last `n` lines, then poll every second until `keep_going` says stop.
///
/// A changed `boot` prints a marker and starts again from 0. A board that cannot be reached (it is reloading)
/// is retried; any other error ends the follow.
pub fn follow(
    api: &Api,
    n: u64,
    json: bool,
    sleeper: &dyn Sleeper,
    keep_going: &dyn Fn() -> bool,
    out: &mut dyn Write,
) -> Result<(), Error> {
    let (mut follower, first) = LogFollower::start(api, n)?;
    emit(out, &first, json)?;
    while keep_going() {
        sleeper.sleep(Duration::from_secs(1));
        if !keep_going() {
            break;
        }
        match follower.poll(api)? {
            LogEvent::Lines(page) => emit(out, &page, json)?,
            LogEvent::Restarted => {
                event(out, "-- board restarted --", json, "restarted", 0).map_err(write_error)?;
            }
            LogEvent::NoAnswer(_) => {}
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use matrix_core::testing::{Fake, reply};
    use std::cell::Cell;

    struct NoSleep;
    impl Sleeper for NoSleep {
        fn sleep(&self, _: Duration) {}
        fn now(&self) -> Duration {
            Duration::ZERO
        }
    }

    fn page(boot: &str, next: u64, dropped: u64, lines: &[(u64, &str)]) -> String {
        let lines: Vec<String> = lines
            .iter()
            .map(|(seq, text)| format!(r#"{{"seq":{seq},"t":{seq},"text":"{text}"}}"#))
            .collect();
        format!(
            r#"{{"boot":"{boot}","next":{next},"dropped":{dropped},"lines":[{}]}}"#,
            lines.join(",")
        )
    }

    fn run_follow(replies: Vec<String>, polls: u32) -> (String, Vec<String>) {
        let mut all = vec![reply(200, r#"{"versions":[1]}"#)];
        all.extend(replies.iter().map(|b| reply(200, b)));
        let fake = Fake::new(all);
        let api = Api::connect(fake.clone()).unwrap();
        let left = Cell::new(polls);
        let keep = || {
            let n = left.get();
            left.set(n.saturating_sub(1));
            n > 0
        };
        let mut out = Vec::new();
        follow(&api, 2, false, &NoSleep, &keep, &mut out).unwrap();
        (String::from_utf8(out).unwrap(), fake.requests())
    }

    #[test]
    fn prints_then_polls_with_since() {
        let (out, requests) = run_follow(
            vec![
                page("b", 2, 0, &[(0, "one"), (1, "two")]),
                page("b", 3, 0, &[(2, "three")]),
            ],
            4,
        );
        assert!(
            out.contains("one") && out.contains("two") && out.contains("three"),
            "{out}"
        );
        assert_eq!(requests[1], "GET /v1/log?limit=2");
        assert_eq!(requests[2], "GET /v1/log?since=2");
    }

    #[test]
    fn a_restart_is_marked_and_follows_from_zero() {
        let (out, requests) = run_follow(
            vec![
                page("old", 5, 0, &[(4, "before")]),
                page("new", 1, 0, &[(0, "boot line")]),
                page("new", 1, 0, &[(0, "boot line")]),
            ],
            6,
        );
        assert!(out.contains("-- board restarted --"), "{out}");
        assert!(out.contains("boot line"));
        assert_eq!(requests[3], "GET /v1/log?since=0");
    }

    #[test]
    fn dropped_lines_are_reported() {
        let (out, _) = run_follow(
            vec![
                page("b", 1, 0, &[(0, "a")]),
                page("b", 60, 7, &[(50, "late")]),
            ],
            4,
        );
        assert!(out.contains("-- 7 lines missed --"), "{out}");
        assert!(out.find("missed").unwrap() < out.find("late").unwrap());
    }

    #[test]
    fn a_board_that_is_down_is_retried() {
        let mut all = vec![
            reply(200, r#"{"versions":[1]}"#),
            reply(200, &page("b", 1, 0, &[(0, "a")])),
        ];
        all.push(Err(matrix_core::Error::Network("refused".into())));
        all.push(reply(200, &page("b", 2, 0, &[(1, "again")])));
        let fake = Fake::new(all);
        let api = Api::connect(fake.clone()).unwrap();
        let left = Cell::new(6);
        let keep = || {
            left.set(left.get() - 1);
            left.get() >= 0
        };
        let mut out = Vec::new();
        follow(&api, 1, false, &NoSleep, &keep, &mut out).unwrap();
        assert!(String::from_utf8(out).unwrap().contains("again"));
    }
}
