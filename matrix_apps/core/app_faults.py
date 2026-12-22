"""Leaves an app alone for a while after it raises, so one app's failure stops neither the board nor the others."""

from .clock import timedelta
from .log import FetchReport

# How long an app that raised is left alone, so a failure that keeps happening does not hold up every pass.
RETRY = timedelta(minutes=1)
# The exceptions a fetch or a changed answer can cause, listed by type. An app is expected to handle its own failures,
# so this is a safety net.
APP_ERRORS = (
    OSError,
    RuntimeError,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    AttributeError,
    MemoryError,
    OverflowError,
    ZeroDivisionError,
)


class AppFaults:
    """Remembers which apps have raised in one kind of work, and until when each is to be left alone."""

    def __init__(self, action):
        """`action` names the work in the log, as in "update weather: ...", where "weather" is the app's config_name."""
        self._action = action
        self._retry_at = {}  # id(app) -> the time from which it may be tried again
        self._reports = {}  # id(app) -> its FetchReport

    def record(self, app, now, error):
        """Leave `app` alone for RETRY from `now`, and log `error` unless it is the one last logged for this app.

        A recovery is not logged: work that succeeds may only be an app with nothing to do yet.
        """
        key = id(app)
        self._retry_at[key] = now + RETRY
        if key not in self._reports:
            self._reports[key] = FetchReport("%s %s" % (self._action, getattr(app, "config_name", type(app).__name__)))
        self._reports[key].report_error(error)

    def resting(self, app, now):
        """Whether `app` raised less than RETRY ago."""
        retry_at = self._retry_at.get(id(app))
        return retry_at is not None and now < retry_at
