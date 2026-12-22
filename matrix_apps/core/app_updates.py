"""Updates every app on each pass of the main loop, so one app's failure stops neither the board nor the others."""

from .clock import timedelta
from .log import FetchReport

# How long an app that raised is left alone, so a failing request does not hold up every pass.
RETRY = timedelta(minutes=1)
# The exceptions a fetch or a changed answer can cause, listed by type. An app is expected to handle its own failures,
# so this is a safety net.
_APP_ERRORS = (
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


class AppUpdates:
    """Runs update() on each app in turn, and keeps going when one of them raises."""

    def __init__(self, apps):
        """`apps` are the configured apps in list order, each with the config_name the log calls it by."""
        self._apps = apps
        self._reports = [FetchReport("update %s" % app.config_name) for app in apps]
        self._retry_at = [None] * len(apps)

    def run(self, now, session):
        """Update every app. One that raises is logged, once per different error, and left alone for RETRY.

        A recovery is not logged: an update that returns may only be an app waiting for its next fetch.
        """
        for index, app in enumerate(self._apps):
            retry_at = self._retry_at[index]
            if retry_at is not None and now < retry_at:
                continue
            try:
                app.update(now, session)
            except _APP_ERRORS as error:
                self._retry_at[index] = now + RETRY
                self._reports[index].report_error(error)
