//! Stopping a wait from another thread.

use std::sync::{Condvar, Mutex, MutexGuard, PoisonError};
use std::time::{Duration, Instant};

use crate::save::Sleeper;

/// The value in `mutex`, locked. A thread that panicked while holding the lock does not make it unusable: the values
/// kept under one here are replaced whole, so they are never half changed.
pub(crate) fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    match mutex.lock() {
        Ok(guard) => guard,
        Err(poisoned) => PoisonError::into_inner(poisoned),
    }
}

/// A `Sleeper` for one call that another thread can end early with `cancel`.
///
/// Cancelling wakes a sleeping wait at once. A request that is already running is left to finish, and what it finds is
/// still returned if it settles the matter. Cancelling undoes nothing: a request the board has been sent stays sent. A
/// token stays cancelled, so each call needs its own.
pub struct CancelToken {
    start: Instant,
    cancelled: Mutex<bool>,
    changed: Condvar,
}

impl CancelToken {
    /// A token that is not cancelled, whose clock starts now.
    pub fn new() -> Self {
        CancelToken {
            start: Instant::now(),
            cancelled: Mutex::new(false),
            changed: Condvar::new(),
        }
    }

    /// End the call that uses this token. Doing it again changes nothing.
    pub fn cancel(&self) {
        *lock(&self.cancelled) = true;
        self.changed.notify_all();
    }
}

impl Default for CancelToken {
    /// The same as `new`.
    fn default() -> Self {
        Self::new()
    }
}

impl Sleeper for CancelToken {
    /// Pause for `duration`, or until the token is cancelled.
    fn sleep(&self, duration: Duration) {
        // The guard and the reason for waking are not needed: the caller asks `cancelled` next.
        drop(
            self.changed
                .wait_timeout_while(lock(&self.cancelled), duration, |cancelled| !*cancelled),
        );
    }

    /// Time since the token was made.
    fn now(&self) -> Duration {
        self.start.elapsed()
    }

    /// Whether `cancel` has been called.
    fn cancelled(&self) -> bool {
        *lock(&self.cancelled)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;

    #[test]
    fn cancelling_from_another_thread_wakes_a_sleep_at_once() {
        let token = Arc::new(CancelToken::new());
        let sleeping = token.clone();
        let sleep = std::thread::spawn(move || {
            sleeping.sleep(Duration::from_secs(60));
            sleeping.now()
        });
        // Time for the thread to fall asleep, so that it is the waking that is tested.
        std::thread::sleep(Duration::from_millis(100));
        token.cancel();
        assert!(sleep.join().unwrap() < Duration::from_secs(30));
        assert!(token.cancelled());
    }

    #[test]
    fn a_token_that_is_not_cancelled_sleeps_the_whole_time() {
        let token = CancelToken::new();
        token.sleep(Duration::from_millis(20));
        assert!(token.now() >= Duration::from_millis(20));
        assert!(!token.cancelled());
    }

    #[test]
    fn a_lock_whose_holder_panicked_still_works() {
        let token = Arc::new(CancelToken::new());
        let held = token.clone();
        let holder = std::thread::spawn(move || {
            let _guard = held.cancelled.lock().unwrap();
            panic!("on purpose, to poison the lock");
        });
        assert!(holder.join().is_err());
        assert!(token.cancelled.is_poisoned());
        token.sleep(Duration::from_millis(1));
        token.cancel();
        assert!(token.cancelled());
    }
}
