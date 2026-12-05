//! A scripted `Transport` for unit tests.

use std::cell::RefCell;
use std::collections::VecDeque;

use crate::client::{Error, Reply, Transport};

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
