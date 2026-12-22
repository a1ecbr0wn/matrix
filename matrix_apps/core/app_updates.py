"""Updates every app on each pass of the main loop, so one app's failure stops neither the board nor the others."""

from .app_faults import APP_ERRORS, AppFaults


class AppUpdates:
    """Runs update() on each app in turn, and keeps going when one of them raises."""

    def __init__(self, apps):
        """`apps` are the configured apps in list order, each with the config_name the log calls it by."""
        self._apps = apps
        self._faults = AppFaults("update")

    def run(self, now, session):
        """Update every app. One that raises is logged, once per different error, and left alone for RETRY."""
        for app in self._apps:
            if self._faults.resting(app, now):
                continue
            try:
                app.update(now, session)
            except APP_ERRORS as error:
                self._faults.record(app, now, error)
