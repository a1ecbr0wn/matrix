from .schedule import is_app_active


class AppCycler:
    """Cycles through a schedule-filtered subset of app_list, one app at a time.

    Each app may define its own cycle_seconds (falls back to default_interval)
    and its own active_days/active_start_hour/active_end_hour window.
    """

    def __init__(self, app_list, default_interval=10):
        self.app_list = app_list
        self.default_interval = default_interval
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
            )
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
