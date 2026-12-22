from .app_faults import APP_ERRORS, AppFaults
from .schedule import is_app_active


def _has_content(app, now):
    """Apps may opt out of their slot when they have nothing worth showing
    (App.has_content); anything without the method always keeps its slot."""
    checker = getattr(app, "has_content", None)
    return True if checker is None else checker(now)


def _scrolling_done(app):
    """Whether the app has shown all of its scrolling text; apps without scrolling_done always have."""
    checker = getattr(app, "scrolling_done", None)
    return True if checker is None else checker()


def _leave(app):
    """Tell the app's scrolling rows it has left the screen, so they start again when it returns."""
    for row in getattr(app, "scroll_rows", ()):
        row.reset()


class AppCycler:
    """Cycles through a schedule-filtered subset of app_list, one app at a time.

    Each app may define its own cycle_seconds (falls back to default_interval)
    and its own active_days/active_start_hour/active_end_hour window, and may
    drop itself from the rotation via has_content(). An app that reports
    scrolling_done() false keeps its slot past the interval. Those windows are read in
    tz_name's local time when it is given (the display's timezone), else on
    the `now` as passed. has_content() always receives `now` unchanged, so it
    gets the caller's UTC time rather than the local wall clock.

    An app that cannot be drawn is taken out of the rotation for a while with set_aside(), as is one whose
    has_content() raises. It is still updated, so better data can bring it back.
    """

    def __init__(self, app_list, default_interval=10, tz_name=None):
        self.app_list = app_list
        self.default_interval = default_interval
        self.tz_name = tz_name
        self.app_index = 0
        self.elapsed = 0.0
        self.live_override = None
        self._shown = None  # the app tick() last saw as current
        self._faults = AppFaults("draw")

    def active_apps(self, now):
        return [
            app
            for app in self.app_list
            if is_app_active(
                now,
                getattr(app, "active_days", None),
                getattr(app, "active_start_hour", None),
                getattr(app, "active_end_hour", None),
                self.tz_name,
            )
            and self._can_show(app, now)
        ]

    def _can_show(self, app, now):
        """Whether `app` has something to show and has not been set aside."""
        if self._faults.resting(app, now):
            return False
        try:
            return _has_content(app, now)
        except APP_ERRORS as error:
            self._faults.record(app, now, error)
            return False

    def set_aside(self, app, now, error):
        """Log that drawing `app`, the current app, raised `error`, and give its place to the next app until RETRY has
        passed."""
        self._faults.record(app, now, error)

    def current_app(self, now):
        if self.live_override is not None:
            return self.live_override
        active = self.active_apps(now)
        if not active:
            return None
        self.app_index %= len(active)
        return active[self.app_index]

    def tick(self, now, dt_seconds):
        if self.live_override is not None:
            return
        active = self.active_apps(now)
        if not active:
            return
        # The index is into the active apps, so it moves when another app leaves or returns; the app on screen keeps
        # its slot.
        if self._shown in active:
            self.app_index = active.index(self._shown)
        self.app_index %= len(active)
        current = active[self.app_index]
        if current is not self._shown:
            # The app on screen dropped out before its time was up, so the one in its place starts a slot of its own.
            self._show(current)
            self.elapsed = 0.0
        interval = getattr(current, "cycle_seconds", None) or self.default_interval
        self.elapsed += dt_seconds
        # An app with a row still scrolling keeps its slot until the whole text has been shown.
        if self.elapsed >= interval and _scrolling_done(current):
            self.elapsed = 0.0
            self.app_index = (self.app_index + 1) % len(active)
            self._show(active[self.app_index])

    def _show(self, app):
        """Note that `app` is the one on screen, and reset the scrolling of the one it replaces."""
        if app is not self._shown:
            _leave(self._shown)
            self._shown = app

    def jump_to(self, index):
        _leave(self._shown)
        self._shown = None
        self.live_override = None
        self.app_index = index
        self.elapsed = 0.0

    def set_live_override(self, app):
        _leave(self._shown)
        self._shown = None
        self.live_override = app

    def clear_live_override(self):
        self.live_override = None
