//! A scripted `Transport` and a clock that does not wait, for unit tests.

use std::cell::{Cell, RefCell};
use std::collections::VecDeque;
use std::time::Duration;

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
    replies: RefCell<VecDeque<Result<Reply, Error>>>,
    log: RefCell<Vec<String>>,
}

impl Fake {
    /// A fake that gives `replies` in order, one per request.
    pub fn new(replies: Vec<Result<Reply, Error>>) -> Self {
        Fake {
            replies: RefCell::new(replies.into()),
            log: RefCell::new(Vec::new()),
        }
    }

    /// Every request so far as `METHOD path`, in order.
    pub fn requests(&self) -> Vec<String> {
        self.log.borrow().clone()
    }
}

impl Transport for Fake {
    fn send(&self, method: &str, path: &str, _body: Option<&str>) -> Result<Reply, Error> {
        self.log.borrow_mut().push(format!("{method} {path}"));
        self.replies
            .borrow_mut()
            .pop_front()
            .unwrap_or_else(|| Err(Error::Network("no more scripted replies".into())))
    }
}

/// A clock that only moves when it sleeps, by the time it is asked for, and that counts the sleeps.
#[derive(Default)]
pub struct CountingSleeper {
    sleeps: Cell<u32>,
    elapsed: Cell<Duration>,
}

impl CountingSleeper {
    /// How many times it was asked to sleep.
    pub fn sleeps(&self) -> u32 {
        self.sleeps.get()
    }
}

impl Sleeper for CountingSleeper {
    fn sleep(&self, duration: Duration) {
        self.sleeps.set(self.sleeps.get() + 1);
        self.elapsed.set(self.elapsed.get() + duration);
    }

    fn now(&self) -> Duration {
        self.elapsed.get()
    }
}
