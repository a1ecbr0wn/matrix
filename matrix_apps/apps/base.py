class App:
    """Common interface for every cycling (and the fixed local clock) app.

    cycle_seconds/active_days/active_start_hour/active_end_hour are all
    optional (None = always active / use AppCycler's default_interval).
    """

    name = "app"
    dot_color = "#3cff5a"
    cycle_seconds = None
    # The ScrollingRows the app draws; the cycler keeps the app on screen until they have finished scrolling.
    scroll_rows = ()
    active_days = None
    active_start_hour = None
    active_end_hour = None

    def update(self, now, session):
        """Fetch/refresh any data this app needs. `session` is an adafruit_requests
        session (or None on host, where network calls aren't exercised)."""
        raise NotImplementedError

    def scrolling_done(self):
        """True when every scrolling row has shown its whole text (see core.marquee.ScrollingRow.finished), or there
        are none. The cycler keeps the app on screen past its slot time until this is true."""
        return all(row.finished() for row in self.scroll_rows)

    def has_content(self, now):
        """False to drop this app out of the cycle entirely for now, rather
        than show an empty or stale frame (see core.state.AppCycler). Default
        True — most apps always have something worth a slot."""
        return True

    def render(self, now):
        """Cycling apps return an AppFrame (core.draw_commands): `icon` is one
        Icon or short Text for the top-right icon area (in that area's own
        local coordinate space), `rows` is up to two Text commands in the
        full-width bottom strip's absolute coordinates (core.layout's
        ROW1_Y/ROW2_Y), and may also hold a Grid; `fullscreen=True` hides
        the clock and the icon. The fixed LocalClockApp is the one exception — it
        returns a flat list of Text commands confined to core.layout's
        clock box, since it isn't part of the icon+rows cycling pattern.
        A compositor (hardware or simulator) turns these into actual pixels —
        apps never touch displayio or any other rendering backend directly."""
        raise NotImplementedError


def apply_schedule(app, instance_config):
    """Set cycle_seconds/active_days/active_start_hour/active_end_hour on `app` from
    whichever of those optional keys are present in an `app` entry's instance_config."""
    app.cycle_seconds = instance_config.get("cycle_seconds")
    app.active_days = instance_config.get("active_days")
    app.active_start_hour = instance_config.get("active_start_hour")
    app.active_end_hour = instance_config.get("active_end_hour")
    return app
