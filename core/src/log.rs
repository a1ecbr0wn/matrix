//! Following the board's log, one request at a time.

use crate::client::{Api, LogPage};
use crate::error::Error;

/// What one look at the log found.
#[derive(Debug, Clone, PartialEq)]
pub enum LogEvent {
    /// The lines since the last look, maybe none, and how many were missed before them (`dropped`).
    Lines(LogPage),
    /// The board restarted, so its log began again. The next look reads the new log from its first line.
    Restarted,
    /// The board could not be reached, as when it is reloading. Looking again may find it.
    NoAnswer(Error),
}

/// A place in the log of one board. The caller decides when to look again, and stops by not looking.
#[derive(Debug, Clone, PartialEq)]
pub struct LogFollower {
    boot: String,
    next: u64,
}

impl LogFollower {
    /// Read the last `n` lines from the board at `api`. Returns them, and a follower for the lines after them.
    pub fn start(api: &Api, n: u64) -> Result<(Self, LogPage), Error> {
        let page = api.log(None, Some(n))?;
        let follower = LogFollower {
            boot: page.boot.clone(),
            next: page.next,
        };
        Ok((follower, page))
    }

    /// Ask the board at `api` once for the lines since the last look. Any failure but an unreachable board is an error.
    pub fn poll(&mut self, api: &Api) -> Result<LogEvent, Error> {
        let page = match api.log(Some(self.next), None) {
            Ok(page) => page,
            Err(e @ Error::Network(_)) => return Ok(LogEvent::NoAnswer(e)),
            Err(e) => return Err(e),
        };
        if page.boot != self.boot {
            self.boot = page.boot;
            self.next = 0;
            return Ok(LogEvent::Restarted);
        }
        self.next = page.next;
        Ok(LogEvent::Lines(page))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::client::LogLine;
    use crate::testing::{Fake, reply};

    /// A page of boot `boot` with one line, `text`, numbered `seq`, after `dropped` missed lines.
    fn page(boot: &str, seq: u64, dropped: u64, text: &str) -> LogPage {
        LogPage {
            boot: boot.into(),
            next: seq + 1,
            dropped,
            lines: vec![LogLine {
                seq,
                t: seq,
                text: text.into(),
            }],
        }
    }

    /// `page` as the board sends it.
    fn body(page: &LogPage) -> String {
        serde_json::to_string(page).unwrap()
    }

    #[test]
    fn follows_across_missed_lines_a_board_that_is_down_and_a_restart() {
        let first = page("a", 4, 0, "one");
        let late = page("a", 60, 7, "late");
        let boot_line = page("b", 0, 0, "boot line");
        let refused = Error::Network("refused".into());
        let fake = Fake::new(vec![
            reply(200, r#"{"versions":[1]}"#),
            reply(200, &body(&first)),
            reply(200, &body(&late)),
            Err(refused.clone()),
            reply(200, &body(&boot_line)),
            reply(200, &body(&boot_line)),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        let (mut follower, start) = LogFollower::start(&api, 2).unwrap();
        assert_eq!(start, first);
        assert_eq!(follower.poll(&api), Ok(LogEvent::Lines(late)));
        assert_eq!(follower.poll(&api), Ok(LogEvent::NoAnswer(refused)));
        assert_eq!(follower.poll(&api), Ok(LogEvent::Restarted));
        assert_eq!(follower.poll(&api), Ok(LogEvent::Lines(boot_line)));
        assert_eq!(
            fake.requests(),
            [
                "GET /versions",
                "GET /v1/log?limit=2",
                "GET /v1/log?since=5",
                "GET /v1/log?since=61",
                "GET /v1/log?since=61",
                "GET /v1/log?since=0"
            ]
        );
    }

    #[test]
    fn a_refused_token_and_a_board_that_is_down_at_the_start_are_errors() {
        let fake = Fake::new(vec![
            reply(200, r#"{"versions":[1]}"#),
            Err(Error::Network("refused".into())),
            reply(200, &body(&page("a", 0, 0, "one"))),
            reply(401, ""),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        assert_eq!(
            LogFollower::start(&api, 2),
            Err(Error::Network("refused".into()))
        );
        let (mut follower, _) = LogFollower::start(&api, 2).unwrap();
        assert_eq!(follower.poll(&api), Err(Error::Unauthorized));
    }
}
