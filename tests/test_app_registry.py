import pytest

from matrix_apps.apps.base import apply_schedule
from matrix_apps.apps.bus import BusApp
from matrix_apps.apps.countdown import CountdownApp
from matrix_apps.apps.football import FootballApp
from matrix_apps.apps.tube_station import TubeStationApp
from matrix_apps.apps.tube_status import TubeStatusApp
from matrix_apps.apps.uk_train_station import UkTrainStationApp
from matrix_apps.apps.uk_train_status import UkTrainStatusApp
from matrix_apps.apps.weather import WeatherApp
from matrix_apps.apps.wifi_qr import WifiQrApp
from matrix_apps.apps.world_clock import WorldClockApp
from matrix_apps.core.app_registry import build_app

API_KEYS = {
    "tfl": "tfl-key",
    "openweather": "ow-key",
    "national_rail": "nr-key",
}


def test_build_world_clock():
    app = build_app({"type": "world_clock", "tz": "America/New_York", "label": "NY"}, API_KEYS)
    assert isinstance(app, WorldClockApp)
    assert app.tz_name == "America/New_York"
    assert app.label == "NY"


def test_build_bus_uses_shared_tfl_key():
    app = build_app({"type": "bus", "stop_id": "490010xxx", "line": "94"}, API_KEYS)
    assert isinstance(app, BusApp)
    assert app.api_key == "tfl-key"
    assert app.stop_id == "490010xxx"
    assert app.line == "94"


def test_build_bus_requires_a_line():
    with pytest.raises(KeyError):
        build_app({"type": "bus", "stop_id": "490010xxx"}, API_KEYS)


def test_build_weather():
    app = build_app({"type": "weather", "location": "London,UK"}, API_KEYS)
    assert isinstance(app, WeatherApp)
    assert app.api_key == "ow-key"
    assert app.location == "London,UK"


def test_build_uk_train_status():
    app = build_app({"type": "uk_train_status", "from_station": "VIC", "to_station": "BMS"}, API_KEYS)
    assert isinstance(app, UkTrainStatusApp)
    assert app.api_key == "nr-key"
    assert app.from_station == "VIC"
    assert app.to_station == "BMS"


def test_build_tube_status():
    app = build_app({"type": "tube_status", "line_id": "district"}, API_KEYS)
    assert isinstance(app, TubeStatusApp)
    assert app.api_key == "tfl-key"
    assert app.line_id == "district"


def test_build_football():
    app = build_app(
        {"type": "football", "team_id": "xxx", "team_label": "AFCW", "team_name": "AFC Wimbledon"},
        API_KEYS,
    )
    assert isinstance(app, FootballApp)
    assert app.team_id == "xxx"
    assert app.team_label == "AFCW"
    assert app.team_name == "AFC Wimbledon"


def test_duplicate_instances_of_same_type_are_independent():
    first = build_app({"type": "bus", "stop_id": "111", "line": "94"}, API_KEYS)
    second = build_app({"type": "bus", "stop_id": "222", "line": "94"}, API_KEYS)
    assert first.stop_id == "111"
    assert second.stop_id == "222"
    assert first.name != second.name


def test_bus_entries_for_the_same_stop_and_different_lines_are_independent():
    first = build_app({"type": "bus", "stop_id": "111", "line": "94"}, API_KEYS)
    second = build_app({"type": "bus", "stop_id": "111", "line": "148"}, API_KEYS)
    assert (first.line, second.line) == ("94", "148")
    assert first.name != second.name


def test_build_tube_station():
    entry = {"type": "tube_station", "station_id": "940GZZLUSFS", "line_id": "district", "direction": "eastbound"}
    app = build_app(entry, API_KEYS)
    assert isinstance(app, TubeStationApp)
    assert app.api_key == "tfl-key"
    assert (app.station_id, app.line_id, app.direction) == ("940GZZLUSFS", "district", "eastbound")
    assert app.label == "DIS"


def test_build_tube_station_takes_a_label():
    entry = {
        "type": "tube_station",
        "station_id": "940GZZLUSFS",
        "line_id": "district",
        "direction": "eastbound",
        "label": "SFS",
    }
    assert build_app(entry, API_KEYS).label == "SFS"


@pytest.mark.parametrize("missing", ["station_id", "line_id", "direction"])
def test_tube_station_requires_its_settings(missing):
    entry = {"type": "tube_station", "station_id": "940GZZLUSFS", "line_id": "district", "direction": "eastbound"}
    del entry[missing]
    with pytest.raises(KeyError):
        build_app(entry, API_KEYS)


def test_the_old_tube_type_is_no_longer_accepted():
    with pytest.raises(ValueError, match="Unknown app type"):
        build_app({"type": "tube", "line_id": "district"}, API_KEYS)


def test_the_old_trains_type_is_no_longer_accepted():
    with pytest.raises(ValueError, match="Unknown app type"):
        build_app({"type": "trains", "from_station": "VIC", "to_station": "BMS"}, API_KEYS)


@pytest.mark.parametrize("old_type", ["train_status", "train_station"])
def test_the_types_before_the_uk_prefix_are_no_longer_accepted(old_type):
    with pytest.raises(ValueError, match="Unknown app type"):
        build_app({"type": old_type, "from_station": "VIC", "to_station": "BMS", "station": "VIC"}, API_KEYS)


def test_build_uk_train_station():
    app = build_app({"type": "uk_train_station", "station": "WIM"}, API_KEYS)
    assert isinstance(app, UkTrainStationApp)
    assert app.api_key == "nr-key"
    assert (app.station, app.to_station) == ("WIM", None)


def test_build_uk_train_station_takes_a_destination():
    app = build_app({"type": "uk_train_station", "station": "WIM", "to_station": "WAT"}, API_KEYS)
    assert app.to_station == "WAT"


def test_uk_train_station_requires_a_station():
    with pytest.raises(KeyError):
        build_app({"type": "uk_train_station", "to_station": "WAT"}, API_KEYS)


def test_unknown_type_raises_clearly():
    with pytest.raises(ValueError):
        build_app({"type": "not_a_real_app"}, API_KEYS)


def test_apply_schedule_sets_optional_fields():
    app = build_app({"type": "weather", "location": "London,UK"}, API_KEYS)
    entry = {
        "type": "weather",
        "location": "London,UK",
        "cycle_seconds": 15,
        "active_days": "MON,TUE",
        "active_start_hour": 7,
        "active_end_hour": 19,
    }
    apply_schedule(app, entry)
    assert app.cycle_seconds == 15
    assert app.active_days == "MON,TUE"
    assert app.active_start_hour == 7
    assert app.active_end_hour == 19


def test_apply_schedule_defaults_to_none_when_unset():
    app = build_app({"type": "weather", "location": "London,UK"}, API_KEYS)
    apply_schedule(app, {"type": "weather", "location": "London,UK"})
    assert app.cycle_seconds is None
    assert app.active_days is None
    assert app.active_start_hour is None
    assert app.active_end_hour is None


def test_football_gets_the_displays_timezone_for_kickoff_times():
    app = build_app(
        {"type": "football", "team_id": "1", "team_label": "AFCW", "team_name": "AFC Wimbledon"},
        API_KEYS,
        "Europe/London",
    )
    assert app.local_tz == "Europe/London"


def test_football_entry_can_override_the_timezone():
    app = build_app(
        {
            "type": "football",
            "team_id": "1",
            "team_label": "AFCW",
            "team_name": "AFC Wimbledon",
            "tz": "America/New_York",
        },
        API_KEYS,
        "Europe/London",
    )
    assert app.local_tz == "America/New_York"


def test_world_clock_rejects_an_unknown_timezone():
    with pytest.raises(ValueError, match="Mars/Olympus"):
        build_app({"type": "world_clock", "tz": "Mars/Olympus", "label": "MARS"}, API_KEYS)


def test_football_rejects_an_unknown_timezone_override():
    entry = {"type": "football", "team_id": "1", "team_label": "AFCW", "team_name": "AFC Wimbledon"}
    entry["tz"] = "Mars/Olympus"
    with pytest.raises(ValueError, match="Mars/Olympus"):
        build_app(entry, API_KEYS, "Europe/London")


def test_build_github_grid_defaults_to_strip_mode():
    from matrix_apps.apps.github_grid import GithubGridApp

    app = build_app({"type": "github_grid", "username": "octocat"}, API_KEYS)
    assert isinstance(app, GithubGridApp)
    assert app.username == "octocat"
    assert app.mode == "strip"


def test_build_github_grid_takes_the_mode():
    assert build_app({"type": "github_grid", "username": "octocat", "mode": "full"}, API_KEYS).mode == "full"


def test_build_github_grid_requires_a_username():
    with pytest.raises(KeyError):
        build_app({"type": "github_grid"}, API_KEYS)


def test_build_github_grid_rejects_an_unknown_mode_and_a_bad_username():
    with pytest.raises(ValueError):
        build_app({"type": "github_grid", "username": "octocat", "mode": "huge"}, API_KEYS)
    with pytest.raises(ValueError):
        build_app({"type": "github_grid", "username": "octo cat"}, API_KEYS)


def test_build_countdown_gets_the_events_and_the_local_zone():
    events = [{"name": "Christmas Day", "date": "12-25"}]
    app = build_app({"type": "countdown", "events": events}, API_KEYS, "Europe/London")
    assert isinstance(app, CountdownApp)
    assert app.local_tz == "Europe/London"
    assert app.events == [("Christmas Day", None, 12, 25)]


@pytest.mark.parametrize(
    "entry",
    [
        {"type": "countdown"},
        {"type": "countdown", "events": []},
        {"type": "countdown", "events": [{"name": "Bad", "date": "02-30"}]},
    ],
)
def test_build_countdown_rejects_a_missing_or_invalid_events_list(entry):
    with pytest.raises(ValueError):
        build_app(entry, API_KEYS, "UTC")


def test_build_wifi_qr_passes_the_entry_to_the_app():
    app = build_app({"type": "wifi_qr", "ssid": "Guest", "password": "secret12"}, API_KEYS)
    assert isinstance(app, WifiQrApp)
    assert [row.text for row in app.render(None).rows[:2]] == ["Guest", "secret12"]


def test_build_wifi_qr_accepts_an_open_hidden_network_without_a_password():
    app = build_app({"type": "wifi_qr", "ssid": "Cafe", "security": "nopass", "hidden": True}, API_KEYS)
    assert isinstance(app, WifiQrApp)


@pytest.mark.parametrize(
    "entry",
    [
        {"type": "wifi_qr", "password": "secret123"},
        {"type": "wifi_qr", "ssid": "Guest"},
        {"type": "wifi_qr", "ssid": "Guest", "password": "secret123", "security": "WEP"},
        {"type": "wifi_qr", "ssid": "Guest", "password": "secret123", "hidden": "yes"},
        {"type": "wifi_qr", "ssid": "s" * 30, "password": "p" * 30},
    ],
)
def test_build_wifi_qr_rejects_a_missing_or_invalid_entry(entry):
    with pytest.raises(ValueError):
        build_app(entry, API_KEYS)


def test_build_wifi_qr_passes_security_and_hidden_to_the_payload():
    base = {"type": "wifi_qr", "ssid": "Guest", "password": "secret123"}
    plain = build_app(base, API_KEYS).render(None).rows[-1].rows
    hidden = build_app({**base, "hidden": True}, API_KEYS).render(None).rows[-1].rows
    open_network = (
        build_app({"type": "wifi_qr", "ssid": "Guest", "security": "nopass"}, API_KEYS).render(None).rows[-1].rows
    )
    assert hidden != plain
    assert open_network != plain


def test_a_name_in_the_entry_is_ignored_by_the_app():
    named = build_app({"name": "ny", "type": "world_clock", "tz": "America/New_York", "label": "NY"}, API_KEYS)
    plain = build_app({"type": "world_clock", "tz": "America/New_York", "label": "NY"}, API_KEYS)
    assert type(named) is type(plain)
    assert (named.tz_name, named.label) == (plain.tz_name, plain.label)


def test_build_stock_chart_defaults_to_the_price():
    from matrix_apps.apps.stock_chart import StockChartApp

    app = build_app({"type": "stock_chart", "symbol": "TSLA"}, API_KEYS)
    assert isinstance(app, StockChartApp)
    assert (app.label, app.show) == ("TSLA", "price")


def test_build_stock_chart_takes_a_label_and_show():
    app = build_app({"type": "stock_chart", "symbol": "^GSPC", "label": "SP500", "show": "change"}, API_KEYS)
    assert (app.label, app.show) == ("SP500", "change")


def test_build_stock_chart_requires_a_symbol():
    with pytest.raises(KeyError):
        build_app({"type": "stock_chart"}, API_KEYS)


def test_build_stock_chart_rejects_a_bad_symbol_show_and_label():
    for entry in (
        {"symbol": "TS LA"},
        {"symbol": "TSLA", "show": "both"},
        {"symbol": "TSLA", "label": ""},
    ):
        with pytest.raises(ValueError):
            build_app({"type": "stock_chart", **entry}, API_KEYS)


def test_build_stock_list_defaults_to_strip_mode():
    from matrix_apps.apps.stock_list import StockListApp

    app = build_app({"type": "stock_list", "symbols": ["TSLA", "^GSPC"]}, API_KEYS)
    assert isinstance(app, StockListApp)
    assert app.mode == "strip"


def test_build_stock_list_takes_the_mode_and_labelled_symbols():
    entry = {"type": "stock_list", "symbols": [{"symbol": "^GSPC", "label": "SP500"}, "TSLA", "VOD.L"], "mode": "full"}
    app = build_app(entry, API_KEYS)
    assert app.mode == "full"


def test_build_stock_list_requires_symbols():
    with pytest.raises(KeyError):
        build_app({"type": "stock_list"}, API_KEYS)


def test_build_stock_list_rejects_a_bad_mode_symbol_and_count():
    for entry in (
        {"symbols": ["TSLA", "^GSPC"], "mode": "huge"},
        {"symbols": ["TSLA", "A B"]},
        {"symbols": ["TSLA"]},
        {"symbols": [], "mode": "full"},
    ):
        with pytest.raises(ValueError):
            build_app({"type": "stock_list", **entry}, API_KEYS)


def test_a_date_app_with_an_unknown_timezone_is_refused():
    with pytest.raises(ValueError, match="Mars/Base"):
        build_app({"type": "date", "tz": "Mars/Base"}, API_KEYS, "Europe/London")
