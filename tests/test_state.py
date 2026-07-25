from datetime import datetime

from matrix_apps.core.state import AppCycler


class FakeApp:
    def __init__(self, name, cycle_seconds=None, active_days=None, active_start_hour=None, active_end_hour=None):
        self.name = name
        self.cycle_seconds = cycle_seconds
        self.active_days = active_days
        self.active_start_hour = active_start_hour
        self.active_end_hour = active_end_hour


NOW = datetime(2024, 1, 1, 12, 0)  # Monday, always within any daytime window used below


def test_current_app_starts_at_first_app():
    apps = [FakeApp("a"), FakeApp("b")]
    cycler = AppCycler(apps)
    assert cycler.current_app(NOW).name == "a"


def test_tick_advances_after_default_interval():
    apps = [FakeApp("a"), FakeApp("b")]
    cycler = AppCycler(apps, default_interval=10)
    cycler.tick(NOW, 9)
    assert cycler.current_app(NOW).name == "a"
    cycler.tick(NOW, 1)
    assert cycler.current_app(NOW).name == "b"


def test_tick_wraps_around_to_first_app():
    apps = [FakeApp("a"), FakeApp("b")]
    cycler = AppCycler(apps, default_interval=10)
    cycler.tick(NOW, 10)
    cycler.tick(NOW, 10)
    assert cycler.current_app(NOW).name == "a"


def test_per_app_cycle_seconds_overrides_default():
    apps = [FakeApp("a", cycle_seconds=2), FakeApp("b")]
    cycler = AppCycler(apps, default_interval=10)
    cycler.tick(NOW, 2)
    assert cycler.current_app(NOW).name == "b"


def test_schedule_filters_inactive_app_out_of_rotation():
    apps = [FakeApp("a"), FakeApp("b", active_start_hour=1, active_end_hour=2)]
    cycler = AppCycler(apps, default_interval=10)
    # "b" is only active 01:00-02:00; NOW is 12:00, so only "a" is in rotation.
    assert [app.name for app in cycler.active_apps(NOW)] == ["a"]
    cycler.tick(NOW, 10)
    assert cycler.current_app(NOW).name == "a"


def test_jump_to_sets_index_and_clears_override():
    apps = [FakeApp("a"), FakeApp("b"), FakeApp("c")]
    cycler = AppCycler(apps)
    cycler.set_live_override(FakeApp("live"))
    cycler.jump_to(2)
    assert cycler.current_app(NOW).name == "c"


def test_live_override_takes_precedence():
    apps = [FakeApp("a"), FakeApp("b")]
    cycler = AppCycler(apps)
    live = FakeApp("live_goal")
    cycler.set_live_override(live)
    assert cycler.current_app(NOW).name == "live_goal"
    cycler.clear_live_override()
    assert cycler.current_app(NOW).name == "a"


def test_current_app_none_when_no_active_apps():
    apps = [FakeApp("a", active_start_hour=1, active_end_hour=2)]
    cycler = AppCycler(apps)
    assert cycler.current_app(NOW) is None
