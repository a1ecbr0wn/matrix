class App:
    """Common interface for every cycling (and the fixed local clock) app.

    cycle_seconds/active_days/active_start_hour/active_end_hour are all
    optional (None = always active / use AppCycler's default_interval).
    """

    name = "app"
    dot_color = "#3cff5a"
    cycle_seconds = None
    active_days = None
    active_start_hour = None
    active_end_hour = None

    def update(self, now, session):
        """Fetch/refresh any data this app needs. `session` is an adafruit_requests
        session (or None on host, where network calls aren't exercised)."""
        raise NotImplementedError

    def render(self, now):
        """Return a list of draw commands (core.draw_commands.Text/Icon) describing the
        app's current frame, in its own local 0-31 x/y coordinate space. A compositor
        (hardware or simulator) turns these into actual pixels — apps never touch
        displayio or any other rendering backend directly."""
        raise NotImplementedError


def apply_schedule(app, instance_config):
    """Set cycle_seconds/active_days/active_start_hour/active_end_hour on `app` from
    whichever of those optional keys are present in a `cycle` entry's instance_config."""
    app.cycle_seconds = instance_config.get("cycle_seconds")
    app.active_days = instance_config.get("active_days")
    app.active_start_hour = instance_config.get("active_start_hour")
    app.active_end_hour = instance_config.get("active_end_hour")
    return app
