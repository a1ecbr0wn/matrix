from datetime import datetime, timezone as dt_timezone

from matrix_apps.apps.local_clock import LocalClockApp
from matrix_apps.apps.world_clock import WorldClockApp
from matrix_apps.core.draw_commands import Text


def test_local_clock_render_returns_expected_text_commands():
    app = LocalClockApp("Europe/London", "LDN")
    now = datetime(2024, 1, 1, 9, 5, 0, tzinfo=dt_timezone.utc)
    app.update(now, session=None)
    commands = app.render(now)
    assert commands == [
        Text(x=2, y=1, text="LDN", color="#a0a0a0", size="small"),
        Text(x=2, y=10, text="09:05", color="#3cff5a", size="large"),
        Text(x=2, y=25, text="MON", color="#1c8a30", size="small"),
    ]


def test_world_clock_render_returns_expected_text_commands():
    app = WorldClockApp("America/New_York", "NY")
    # 2024-01-01 09:05 UTC -> New York is UTC-5 in January (EST) -> 04:05
    now = datetime(2024, 1, 1, 9, 5, 0, tzinfo=dt_timezone.utc)
    app.update(now, session=None)
    commands = app.render(now)
    assert commands == [
        Text(x=2, y=4, text="NY", color="#a0a0a0", size="small"),
        Text(x=2, y=14, text="04:05", color="#3cff5a", size="large"),
    ]


def test_stub_apps_render_no_commands_yet():
    from matrix_apps.apps.bus import BusApp
    from matrix_apps.apps.weather import WeatherApp
    from matrix_apps.apps.trains import TrainsApp
    from matrix_apps.apps.tube import TubeApp
    from matrix_apps.apps.football import FootballApp

    now = datetime(2024, 1, 1, 9, 5, 0, tzinfo=dt_timezone.utc)
    apps = [
        BusApp("key", "490010xxx"),
        WeatherApp("key", "London,UK"),
        TrainsApp("key", "VIC", "BMS"),
        TubeApp("key", "district"),
        FootballApp("key", "xxx", "AFCW", "AFC Wimbledon"),
    ]
    for app in apps:
        assert app.render(now) == []
