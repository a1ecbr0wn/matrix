from datetime import datetime
from datetime import timezone as dt_timezone

from matrix_apps.apps.local_clock import LocalClockApp
from matrix_apps.apps.world_clock import WorldClockApp
from matrix_apps.core.draw_commands import AppFrame, Text
from matrix_apps.core.pixel_icons import centered_icon


def test_local_clock_render_returns_expected_text_commands():
    # The local clock is the one app that returns a flat Text list (it is
    # composited into the fixed top-left clock box, not an AppFrame).
    app = LocalClockApp("Europe/London", "LDN")
    now = datetime(2024, 1, 1, 9, 5, 0, tzinfo=dt_timezone.utc)
    app.update(now, session=None)
    commands = app.render(now)
    assert commands == [
        Text(x=2, y=0, text="LDN", color="#a0a0a0", size="small"),
        Text(x=20, y=0, text="MON", color="#1c5ab4", size="small"),
        Text(x=2, y=7, text="09:05", color="#3c8cff", size="large"),
    ]


def test_world_clock_render_returns_a_clock_icon_the_label_and_the_time():
    app = WorldClockApp("America/New_York", "NY")
    # 2024-01-01 09:05 UTC -> New York is UTC-5 in January (EST) -> 04:05
    now = datetime(2024, 1, 1, 9, 5, 0, tzinfo=dt_timezone.utc)
    app.update(now, session=None)
    assert app.render(now) == AppFrame(
        icon=centered_icon("clock", "#3cff5a"),
        rows=[
            Text(x=28, y=16, text="NY", color="#a0a0a0", size="small"),
            Text(x=17, y=24, text="04:05", color="#3cff5a", size="large"),
        ],
    )
