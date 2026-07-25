from ..apps.world_clock import WorldClockApp
from ..apps.bus import BusApp
from ..apps.weather import WeatherApp
from ..apps.trains import TrainsApp
from ..apps.tube import TubeApp
from ..apps.football import FootballApp


def _build_world_clock(instance_config, api_keys):
    return WorldClockApp(instance_config["tz"], instance_config["label"])


def _build_bus(instance_config, api_keys):
    return BusApp(api_keys.get("tfl"), instance_config["stop_id"])


def _build_weather(instance_config, api_keys):
    return WeatherApp(api_keys.get("openweather"), instance_config["location"])


def _build_trains(instance_config, api_keys):
    return TrainsApp(api_keys.get("national_rail"), instance_config["from_station"], instance_config["to_station"])


def _build_tube(instance_config, api_keys):
    return TubeApp(api_keys.get("tfl"), instance_config["line_id"])


def _build_football(instance_config, api_keys):
    return FootballApp(
        api_keys.get("rapidapi"),
        instance_config["team_id"],
        instance_config["team_label"],
        instance_config["team_name"],
    )


FACTORIES = {
    "world_clock": _build_world_clock,
    "bus": _build_bus,
    "weather": _build_weather,
    "trains": _build_trains,
    "tube": _build_tube,
    "football": _build_football,
}


def build_app(instance_config, api_keys):
    app_type = instance_config["type"]
    try:
        factory = FACTORIES[app_type]
    except KeyError:
        raise ValueError("Unknown app type in cycle entry: %r" % (app_type,))
    return factory(instance_config, api_keys)
