from .schedule import is_app_active


def _has_content(app, now):
    """Apps may opt out of their slot when they have nothing worth showing
    (App.has_content); anything without the method always keeps its slot."""
    checker = getattr(app, "has_content", None)
    return True if checker is None else checker(now)


class AppCycler:
    """Cycles through a schedule-filtered subset of app_list, one app at a time.

    Each app may define its own cycle_seconds (falls back to default_interval)
    and its own active_days/active_start_hour/active_end_hour window, and may
    drop itself from the rotation via has_content(). Those windows are read in
    tz_name's local time when it is given (the display's timezone), else on
    the `now` as passed. has_content() always receives `now` unchanged, so it
    gets the caller's UTC time rather than the local wall clock.
    """

    def __init__(self, app_list, default_interval=10, tz_name=None):
        self.app_list = app_list
        self.default_interval = default_interval
        self.tz_name = tz_name
        self.app_index = 0
        self.elapsed = 0.0
        self.live_override = None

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
            and _has_content(app, now)
        ]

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
        self.app_index %= len(active)
        current = active[self.app_index]
        interval = getattr(current, "cycle_seconds", None) or self.default_interval
        self.elapsed += dt_seconds
        if self.elapsed >= interval:
            self.elapsed = 0.0
            self.app_index = (self.app_index + 1) % len(active)

    def jump_to(self, index):
        self.live_override = None
        self.app_index = index
        self.elapsed = 0.0

    def set_live_override(self, app):
        self.live_override = app

    def clear_live_override(self):
        self.live_override = None
