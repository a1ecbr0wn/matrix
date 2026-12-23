import json
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from pathlib import Path

import pytest

from matrix_apps.apps.tube_station import TubeStationApp
from matrix_apps.apps.uk_train_station import UkTrainStationApp
from matrix_apps.apps.uk_train_status import UkTrainStatusApp
from matrix_apps.apps.weather import WeatherApp
from matrix_apps.core.app_registry import build_app
from matrix_apps.simulator.test_data import _TODAY as STARTED
from matrix_apps.simulator.test_data import WEATHER_CONDITIONS, FakeTestSession

EXAMPLE_CONFIG = json.loads((Path(__file__).parent.parent / "config.json.example").read_text())


def test_get_returns_fixture_matching_url_substring():
    session = FakeTestSession()
    response = session.get("https://api.openweathermap.org/data/2.5/weather?q=London%2CUK")
    data = response.json()
    assert data["main"]["temp"] == 18.4
    assert data["weather"][0]["main"] == "Clouds"


def test_get_raises_for_unregistered_url():
    session = FakeTestSession()
    with pytest.raises(LookupError):
        session.get("https://example.com/not-a-fixture")


def test_response_close_is_a_noop():
    session = FakeTestSession()
    response = session.get("https://api.openweathermap.org/data/2.5/weather")
    response.close()  # must not raise


def test_weather_app_renders_real_data_via_fake_session():
    app = WeatherApp("key", "London,UK")
    now = datetime(2026, 7, 27, 12, 0, 0, tzinfo=dt_timezone.utc)
    app.update(now, FakeTestSession())
    assert app.temp_c == 18
    assert app.condition == "Clouds"
    assert app.render(now)  # no longer the "no data" marquee


def test_get_cycles_through_all_weather_conditions():
    session = FakeTestSession()
    conditions = [
        session.get("https://api.openweathermap.org/data/2.5/weather").json()["weather"][0]["main"]
        for _ in WEATHER_CONDITIONS
    ]
    assert conditions == [c["weather"][0]["main"] for c in WEATHER_CONDITIONS]


def test_get_wraps_around_after_full_cycle():
    session = FakeTestSession()
    for _ in WEATHER_CONDITIONS:
        session.get("https://api.openweathermap.org/data/2.5/weather")
    wrapped = session.get("https://api.openweathermap.org/data/2.5/weather").json()
    assert wrapped == WEATHER_CONDITIONS[0]


def test_weather_app_shows_different_condition_each_refresh():
    app = WeatherApp("key", "London,UK")
    session = FakeTestSession()
    now = datetime(2026, 7, 27, 12, 0, 0, tzinfo=dt_timezone.utc)
    seen = []
    for i in range(len(WEATHER_CONDITIONS)):
        app.update(now + timedelta(minutes=11) * i, session)
        seen.append(app.condition)
    assert seen == [c["weather"][0]["main"] for c in WEATHER_CONDITIONS]


def test_tube_station_app_renders_the_eastbound_trains_via_fake_session():
    app = TubeStationApp("key", "940GZZLUSFS", "district", "eastbound")
    now = datetime(2024, 1, 1, 9, 0, 0, tzinfo=dt_timezone.utc)
    app.update(now, FakeTestSession())
    assert [row.text for row in app.render(now).rows] == ["DIS", "3M 9M 21M"]


def test_uk_train_station_app_renders_the_next_trains_via_fake_session():
    app = UkTrainStationApp("key", "WIM", "WAT")
    app.update(STARTED, FakeTestSession())  # its boards are timed from the moment the simulator started
    assert [row.text for row in app.render(STARTED).rows] == ["5M LONDON WATERLOO", "THEN 14M,20M"]


def test_uk_train_status_app_reads_its_own_boards_via_fake_session():
    app = UkTrainStatusApp("key", "WIM", "WAT")
    now = datetime(2024, 1, 1, 9, 0, 0, tzinfo=dt_timezone.utc)
    app.update(now, FakeTestSession())
    assert app.status == "GOOD"


def test_github_grid_app_renders_the_canned_contributions_page():
    from matrix_apps.apps.github_grid import GithubGridApp
    from matrix_apps.core.draw_commands import Grid

    now = datetime(2026, 7, 27, 12, 0, 0, tzinfo=dt_timezone.utc)
    app = GithubGridApp("octocat")
    app.update(now, FakeTestSession())
    (grid,) = app.render(now).rows
    assert isinstance(grid, Grid)
    assert len(grid.rows) == 14
    assert {digit for row in grid.rows for digit in row} == set("012345")


@pytest.mark.parametrize("entry", EXAMPLE_CONFIG["app"], ids=lambda entry: entry["name"])
def test_every_app_in_the_example_configuration_has_canned_data(entry):
    app = build_app(entry, EXAMPLE_CONFIG["api_keys"], EXAMPLE_CONFIG["local_clock"]["tz"])
    session = FakeTestSession()
    for _ in entry.get("symbols", [None]):  # stock_list fetches one symbol a pass
        app.update(STARTED, session)  # raises LookupError for a URL with no fixture
