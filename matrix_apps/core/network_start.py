"""Waiting for the network at start-up: Wi-Fi, then an address, then NTP, retried until all three work.

No board imports: the board's actions are passed in, so the order and the messages can be tested off the board.
"""

import time

from .log import log

NO_WIFI = "no wifi"
NO_IP_ADDRESS = "no ip address"
NO_INTERNET = "no internet"
RETRY_SECONDS = 20

# What a failed join or sync raises, TypeError being what a join with no SSID in settings.toml raises. Anything else is
# a bug and is not hidden.
_NETWORK_ERRORS = (ConnectionError, OSError, ValueError, RuntimeError, MemoryError, TypeError)


class NetworkStart:
    """Join Wi-Fi, check for an address and sync the clock, trying again every RETRY_SECONDS until all three succeed."""

    def __init__(self, join, address, sync, show, sleep=time.sleep):
        """`join()` and `sync()` raise one of the network errors on failure; `address()` returns the board's address,
        or None when it has none. `show(message)` puts the message on the panel. `sleep(seconds)` is the wait.
        """
        self._join = join
        self._address = address
        self._sync = sync
        self._show = show
        self._sleep = sleep

    def run(self):
        """Return once the board has joined Wi-Fi, has an address and has synced its clock.

        A failed attempt is logged as one line, shown on the panel as the message for the stage that failed, and
        followed by a wait of RETRY_SECONDS. A board that comes up at the first attempt shows and logs nothing.
        """
        while True:
            message, error = self._attempt()
            if message is None:
                return
            log(f"network: {message}" + (f" ({type(error).__name__}: {error})" if error is not None else ""))
            self._show(message)
            self._sleep(RETRY_SECONDS)

    def _attempt(self):
        """One pass over the three stages. Returns (None, None) when all succeed, otherwise the message for the first
        stage that failed and the error it raised (None when the stage failed without one)."""
        try:
            self._join()
        except _NETWORK_ERRORS as error:
            return NO_WIFI, error
        if self._address() is None:
            return NO_IP_ADDRESS, None
        try:
            self._sync()
        except _NETWORK_ERRORS as error:
            return NO_INTERNET, error
        return None, None
