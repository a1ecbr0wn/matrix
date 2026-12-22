from datetime import datetime, timezone

from matrix_apps.core.app_faults import RETRY
from matrix_apps.core.marquee import ScrollingRow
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


class ContentlessApp(FakeApp):
    """An app that opts out of its slot (App.has_content) — e.g. football with
    no fixture left to show."""

    def has_content(self, now):
        return False


def test_app_without_content_is_dropped_from_rotation():
    apps = [FakeApp("a"), ContentlessApp("b"), FakeApp("c")]
    cycler = AppCycler(apps)
    assert [app.name for app in cycler.active_apps(NOW)] == ["a", "c"]


def test_app_without_content_is_never_the_current_app():
    apps = [ContentlessApp("a"), FakeApp("b")]
    cycler = AppCycler(apps)
    assert cycler.current_app(NOW).name == "b"


def test_current_app_none_when_no_app_has_content():
    cycler = AppCycler([ContentlessApp("a"), ContentlessApp("b")])
    assert cycler.current_app(NOW) is None


def test_apps_without_a_has_content_method_keep_their_slot():
    # FakeApp deliberately doesn't define has_content — duck-typed apps
    # predating the protocol must still cycle normally.
    cycler = AppCycler([FakeApp("a")])
    assert [app.name for app in cycler.active_apps(NOW)] == ["a"]


def test_cycler_reads_app_hours_in_the_display_timezone():
    app = FakeApp("a")
    app.active_start_hour, app.active_end_hour = 9, 17
    utc_morning = datetime(2024, 7, 1, 8, 30, tzinfo=timezone.utc)  # 09:30 in London in July
    assert AppCycler([app], tz_name="Europe/London").active_apps(utc_morning) == [app]
    assert AppCycler([app]).active_apps(utc_morning) == []


def test_cycler_drops_an_app_outside_its_local_hours():
    app = FakeApp("a")
    app.active_start_hour, app.active_end_hour = 9, 17
    utc_evening = datetime(2024, 7, 1, 16, 30, tzinfo=timezone.utc)  # 17:30 in London in July
    assert AppCycler([app], tz_name="Europe/London").active_apps(utc_evening) == []
    assert AppCycler([app]).active_apps(utc_evening) == [app]


class ScrollingApp(FakeApp):
    def __init__(self, name, **kwargs):
        super().__init__(name, **kwargs)
        self.done = False

    def scrolling_done(self):
        return self.done


def test_an_app_still_scrolling_keeps_its_slot_past_the_interval():
    apps = [ScrollingApp("a"), FakeApp("b")]
    cycler = AppCycler(apps, default_interval=10)
    cycler.tick(NOW, 10)
    cycler.tick(NOW, 5)
    assert cycler.current_app(NOW).name == "a"


def test_the_app_leaves_as_soon_as_its_scrolling_is_done():
    apps = [ScrollingApp("a"), FakeApp("b")]
    cycler = AppCycler(apps, default_interval=10)
    cycler.tick(NOW, 12)
    apps[0].done = True
    cycler.tick(NOW, 0.1)
    assert cycler.current_app(NOW).name == "b"


def test_scrolling_finishing_before_the_interval_does_not_shorten_the_slot():
    apps = [ScrollingApp("a"), FakeApp("b")]
    apps[0].done = True
    cycler = AppCycler(apps, default_interval=10)
    cycler.tick(NOW, 9)
    assert cycler.current_app(NOW).name == "a"


def test_an_app_with_no_scrolling_done_method_leaves_on_time():
    cycler = AppCycler([FakeApp("a"), FakeApp("b")], default_interval=10)
    cycler.tick(NOW, 10)
    assert cycler.current_app(NOW).name == "b"


WIDE = "LEYTON ORIENT VS AFC WIMBLEDON"  # 120 px in the small font, wider than the 64 px strip


class FakeClock:
    """Integer nanoseconds, as time.monotonic_ns."""

    def __init__(self):
        self.now = 100_000_000_000

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += round(seconds * 1e9)


class RowApp(FakeApp):
    """An app with real scrolling rows, as the football app has."""

    def __init__(self, name, row, text, **kwargs):
        super().__init__(name, **kwargs)
        self.row = row
        self.text = text
        self.scroll_rows = (row,)

    def scrolling_done(self):
        return self.row.finished()


class ResetRecorder:
    def __init__(self):
        self.resets = 0

    def reset(self):
        self.resets += 1


def test_an_app_left_by_the_cycle_has_its_rows_reset():
    recorder = ResetRecorder()
    first = FakeApp("a")
    first.scroll_rows = (recorder,)
    cycler = AppCycler([first, FakeApp("b")], default_interval=10)
    cycler.tick(NOW, 1)
    assert recorder.resets == 0
    cycler.tick(NOW, 10)  # moves on to b
    cycler.tick(NOW, 0.1)  # the cycler sees b is now current
    assert recorder.resets == 1


def test_jump_to_and_a_live_override_reset_the_app_being_left():
    recorder = ResetRecorder()
    first = FakeApp("a")
    first.scroll_rows = (recorder,)
    cycler = AppCycler([first, FakeApp("b")], default_interval=10)
    cycler.tick(NOW, 1)
    cycler.jump_to(1)
    assert recorder.resets == 1
    cycler.jump_to(0)
    cycler.tick(NOW, 1)
    cycler.set_live_override(FakeApp("live"))
    assert recorder.resets == 2


def _seconds_on_screen(text, default_interval=10):
    """How long a row of text keeps its app current, drawn twice a second as the main loop does."""
    clock = FakeClock()
    row = ScrollingRow(16, size="small", clock=clock)
    app = RowApp("a", row, text)
    cycler = AppCycler([app, FakeApp("b")], default_interval=default_interval)
    seconds = 0.0
    while cycler.current_app(NOW).name == "a" and seconds < 60:
        row.render(text)
        cycler.tick(NOW, 0.5)
        clock.advance(0.5)
        seconds += 0.5
    return seconds


def test_a_scrolling_row_shorter_than_the_slot_leaves_the_slot_time_to_decide():
    # 80 px: 1 s pause + 0.8 s to the end + 1 s hold + 0.8 s back + 1 s pause + 0.8 s + 1 s hold is 6.4 s, shorter
    # than the 10 s slot.
    assert 10 <= _seconds_on_screen("X" * 20) <= 11


def test_a_real_scrolling_row_holds_the_slot_until_it_has_been_to_the_end_back_and_to_the_end_again():
    # 120 px: 1 s pause + 2.8 s to the end + 1 s hold + 2.8 s back + 1 s pause + 2.8 s + 1 s hold is 12.4 s, longer
    # than the 10 s slot.
    assert 12.4 <= _seconds_on_screen(WIDE) <= 13.5


def test_a_row_longer_than_the_slot_extends_it():
    text = "X" * 40  # 160 px: 2 s of pauses + 3 legs of 4.8 s + 2 s of holds is 18.4 s
    assert 18.4 <= _seconds_on_screen(text) <= 19.5


def test_an_app_set_aside_gives_its_place_to_the_next_app_until_the_retry_time(mocker):
    mocker.patch("matrix_apps.core.log.log")
    apps = [FakeApp("a"), FakeApp("b"), FakeApp("c")]
    cycler = AppCycler(apps, default_interval=10)
    cycler.tick(NOW, 10)
    cycler.set_aside(apps[1], NOW, ValueError("bad"))
    assert cycler.current_app(NOW).name == "c"
    assert [app.name for app in cycler.active_apps(NOW + RETRY / 2)] == ["a", "c"]
    assert [app.name for app in cycler.active_apps(NOW + RETRY)] == ["a", "b", "c"]


def test_the_app_after_one_set_aside_gets_its_whole_slot(mocker):
    mocker.patch("matrix_apps.core.log.log")
    apps = [FakeApp("a"), FakeApp("b"), FakeApp("c")]
    cycler = AppCycler(apps, default_interval=10)
    cycler.tick(NOW, 9)
    cycler.set_aside(apps[0], NOW, ValueError("bad"))
    cycler.tick(NOW, 9)
    assert cycler.current_app(NOW).name == "b"


def test_there_is_no_current_app_while_the_only_one_is_set_aside(mocker):
    mocker.patch("matrix_apps.core.log.log")
    app = FakeApp("a")
    cycler = AppCycler([app])
    cycler.set_aside(app, NOW, ValueError("bad"))
    assert cycler.current_app(NOW) is None
    cycler.tick(NOW, 1)
    assert cycler.current_app(NOW + RETRY) is app


def test_an_app_whose_has_content_raises_is_set_aside_and_logged_once(mocker):
    log = mocker.patch("matrix_apps.core.log.log")
    broken = FakeApp("a")
    broken.config_name = "football"
    broken.has_content = mocker.Mock(side_effect=TypeError("bad kickoff"))
    cycler = AppCycler([broken, FakeApp("b")])
    for _ in range(3):
        assert cycler.current_app(NOW).name == "b"
    broken.has_content.assert_called_once_with(NOW)
    log.assert_called_once_with("draw football: TypeError: bad kickoff")


def test_an_app_that_returns_does_not_take_the_slot_of_the_one_showing(mocker):
    mocker.patch("matrix_apps.core.log.log")
    apps = [FakeApp("a"), FakeApp("b"), FakeApp("c")]
    cycler = AppCycler(apps, default_interval=10)
    cycler.tick(NOW, 10)
    cycler.set_aside(apps[1], NOW, ValueError("bad"))
    cycler.tick(NOW, 5)
    cycler.tick(NOW + RETRY, 4)
    assert cycler.current_app(NOW + RETRY).name == "c"
    cycler.tick(NOW + RETRY, 1)
    assert cycler.current_app(NOW + RETRY).name == "a"


def test_an_app_that_drops_out_does_not_cut_short_the_one_showing(mocker):
    apps = [FakeApp("a"), FakeApp("b"), FakeApp("c")]
    cycler = AppCycler(apps, default_interval=10)
    cycler.tick(NOW, 10)
    cycler.tick(NOW, 5)
    apps[0].has_content = mocker.Mock(return_value=False)
    cycler.tick(NOW, 4)
    assert cycler.current_app(NOW).name == "b"


def test_the_app_after_one_that_ran_out_of_content_gets_its_whole_slot(mocker):
    apps = [FakeApp("a"), FakeApp("b")]
    cycler = AppCycler(apps, default_interval=10)
    cycler.tick(NOW, 9)
    apps[0].has_content = mocker.Mock(return_value=False)
    cycler.tick(NOW, 0)
    apps[0].has_content.return_value = True
    cycler.tick(NOW, 9)
    assert cycler.current_app(NOW).name == "b"
