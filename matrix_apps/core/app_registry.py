from ..apps.bus import BusApp
from ..apps.claude_usage import ClaudeUsageApp
from ..apps.countdown import CountdownApp
from ..apps.date import DateApp
from ..apps.football import FootballApp
from ..apps.github_grid import GithubGridApp
from ..apps.stock_chart import StockChartApp
from ..apps.stock_list import StockListApp
from ..apps.tube_station import TubeStationApp
from ..apps.tube_status import TubeStatusApp
from ..apps.uk_train_station import UkTrainStationApp
from ..apps.uk_train_status import UkTrainStatusApp
from ..apps.weather import WeatherApp
from ..apps.wifi_qr import WifiQrApp
from ..apps.world_clock import WorldClockApp
from .clock import check_timezone


def _build_world_clock(instance_config, api_keys, local_tz):
    """Build a WorldClockApp, checking its tz with check_timezone (ValueError if unknown) and that its label is text."""
    tz = check_timezone(instance_config["tz"])
    label = instance_config["label"]
    if not isinstance(label, str):  # render takes len() of it, which would fail in the display loop
        raise ValueError("world_clock label must be text")  # noqa: TRY004 - callers catch ValueError
    return WorldClockApp(tz, label)


def _build_bus(instance_config, api_keys, local_tz):
    return BusApp(api_keys.get("tfl"), instance_config["stop_id"], instance_config["line"])


def _build_weather(instance_config, api_keys, local_tz):
    return WeatherApp(api_keys.get("openweather"), instance_config["location"])


def _build_uk_train_status(instance_config, api_keys, local_tz):
    """Build a UkTrainStatusApp for the entry's from_station and to_station."""
    return UkTrainStatusApp(
        api_keys.get("national_rail"), instance_config["from_station"], instance_config["to_station"]
    )


def _build_uk_train_station(instance_config, api_keys, local_tz):
    """Build a UkTrainStationApp for the entry's station, and its to_station if it has one."""
    return UkTrainStationApp(
        api_keys.get("national_rail"), instance_config["station"], instance_config.get("to_station")
    )


def _build_tube_status(instance_config, api_keys, local_tz):
    """Build a TubeStatusApp for the entry's line_id."""
    return TubeStatusApp(api_keys.get("tfl"), instance_config["line_id"])


def _build_tube_station(instance_config, api_keys, local_tz):
    """Build a TubeStationApp. The entry's label is optional and defaulted by the app.

    Raises ValueError for an empty direction.
    """
    return TubeStationApp(
        api_keys.get("tfl"),
        instance_config["station_id"],
        instance_config["line_id"],
        instance_config["direction"],
        instance_config.get("label"),
    )


def _build_football(instance_config, api_keys, local_tz):
    """Build a FootballApp. A tz (instance's, else local_tz) is checked with check_timezone when set."""
    tz = instance_config.get("tz", local_tz)
    if tz is not None:
        check_timezone(tz)
    return FootballApp(
        instance_config["team_id"],
        instance_config["team_label"],
        instance_config["team_name"],
        # Kickoff times are shown on the local clock's timezone, so they match
        # the wall clock beside them rather than the API's UTC.
        local_tz=tz,
    )


def _build_github_grid(instance_config, api_keys, local_tz):
    """Build a GithubGridApp for the entry's username. The mode is optional and defaults to "strip".

    Raises ValueError for an invalid username or an unknown mode.
    """
    return GithubGridApp(instance_config["username"], instance_config.get("mode", "strip"))


def _build_stock_chart(instance_config, api_keys, local_tz):
    """Build a StockChartApp for the entry's symbol. The label is optional, and show defaults to "price".

    Raises ValueError for an invalid symbol, label or show.
    """
    return StockChartApp(instance_config["symbol"], instance_config.get("label"), instance_config.get("show", "price"))


def _build_stock_list(instance_config, api_keys, local_tz):
    """Build a StockListApp for the entry's symbols. The mode is optional and defaults to "strip".

    Raises ValueError for a symbols value that is not a list, an invalid symbol, label or mode, or fewer symbols
    than the mode needs.
    """
    return StockListApp(instance_config["symbols"], instance_config.get("mode", "strip"))


def _build_claude_usage(instance_config, api_keys, local_tz):
    """Build a ClaudeUsageApp, which has no settings of its own."""
    return ClaudeUsageApp()


def _build_countdown(instance_config, api_keys, local_tz):
    """Build a CountdownApp for the entry's events, counting days on the local clock's date.

    Raises ValueError for a missing or empty events list or an invalid event.
    """
    return CountdownApp(instance_config.get("events"), local_tz)


def _build_date(instance_config, api_keys, local_tz):
    """Build a DateApp. The tz is optional and defaults to the local clock's.

    Raises ValueError for an unknown timezone.
    """
    return DateApp(check_timezone(instance_config.get("tz", local_tz)))


def _build_wifi_qr(instance_config, api_keys, local_tz):
    """Build a WifiQrApp for the entry's ssid. The password (needed for WPA), security (default "WPA") and hidden
    (default false) are optional in the entry.

    Raises ValueError for a missing or invalid entry, or one too long for the panel, and ImportError if the
    adafruit_miniqr library is missing.
    """
    return WifiQrApp(
        instance_config.get("ssid"),
        instance_config.get("password"),
        instance_config.get("security", "WPA"),
        instance_config.get("hidden", False),
    )


FACTORIES = {
    "world_clock": _build_world_clock,
    "bus": _build_bus,
    "weather": _build_weather,
    "uk_train_status": _build_uk_train_status,
    "uk_train_station": _build_uk_train_station,
    "tube_status": _build_tube_status,
    "tube_station": _build_tube_station,
    "football": _build_football,
    "github_grid": _build_github_grid,
    "stock_chart": _build_stock_chart,
    "stock_list": _build_stock_list,
    "claude_usage": _build_claude_usage,
    "countdown": _build_countdown,
    "date": _build_date,
    "wifi_qr": _build_wifi_qr,
}


def build_app(instance_config, api_keys, local_tz=None):
    """Build one app entry. local_tz is the display's own timezone (the local
    clock's), for apps that render times and should match the clock beside them.

    An entry may carry an optional "name", which no app reads; config_validation uses it in error paths.

    Raises ValueError with "Unknown app type: %r" for a type not in FACTORIES, for an unknown timezone in the
    entry, or for a world_clock label that is not text. Raises KeyError for a missing required key, such as "type" or
    a setting the app needs."""
    app_type = instance_config["type"]
    try:
        factory = FACTORIES[app_type]
    except KeyError:
        raise ValueError("Unknown app type: %r" % (app_type,))
    return factory(instance_config, api_keys, local_tz)
