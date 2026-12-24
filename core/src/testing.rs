//! A scripted `Transport` and a clock that does not wait, for unit tests.

use std::collections::VecDeque;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use crate::cancel::lock;
use crate::client::{Reply, Transport};
use crate::error::Error;
use crate::save::Sleeper;

/// A scripted answer, `Ok` with `status` and `body`, ready to queue on a `Fake`.
pub fn reply(status: u16, body: &str) -> Result<Reply, Error> {
    Ok(Reply {
        status,
        body: body.to_string(),
    })
}

/// Answers each request with the next scripted reply and records `METHOD path`.
pub struct Fake {
    replies: Mutex<VecDeque<Result<Reply, Error>>>,
    log: Mutex<Vec<String>>,
}

impl Fake {
    /// A fake that gives `replies` in order, one per request, ready to share with an `Api`. After the last it gives a
    /// `Network` error.
    pub fn new(replies: Vec<Result<Reply, Error>>) -> Arc<Self> {
        Arc::new(Fake {
            replies: Mutex::new(replies.into()),
            log: Mutex::new(Vec::new()),
        })
    }

    /// Every request so far as `METHOD path`, in order.
    pub fn requests(&self) -> Vec<String> {
        lock(&self.log).clone()
    }
}

impl Transport for Fake {
    fn send(&self, method: &str, path: &str, _body: Option<&str>) -> Result<Reply, Error> {
        lock(&self.log).push(format!("{method} {path}"));
        lock(&self.replies)
            .pop_front()
            .unwrap_or_else(|| Err(Error::Network("no more scripted replies".into())))
    }
}

/// A clock that moves only when it sleeps, by the time asked for, and counts the sleeps. It can be cancelled after a
/// number of them.
#[derive(Default)]
pub struct CountingSleeper {
    /// How many times it slept, and for how long in all.
    slept: Mutex<(u32, Duration)>,
    cancel_after: Option<u32>,
}

impl CountingSleeper {
    /// A clock that is cancelled once it has slept `sleeps` times: from the start when that is 0.
    pub fn cancelled_after(sleeps: u32) -> Self {
        CountingSleeper {
            cancel_after: Some(sleeps),
            ..Self::default()
        }
    }

    /// How many times it was asked to sleep.
    pub fn sleeps(&self) -> u32 {
        lock(&self.slept).0
    }
}

impl Sleeper for CountingSleeper {
    fn sleep(&self, duration: Duration) {
        let mut slept = lock(&self.slept);
        slept.0 += 1;
        slept.1 += duration;
    }

    fn now(&self) -> Duration {
        lock(&self.slept).1
    }

    fn cancelled(&self) -> bool {
        self.cancel_after
            .is_some_and(|limit| self.sleeps() >= limit)
    }
}
