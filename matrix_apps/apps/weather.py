from .base import App


class WeatherApp(App):
    """OpenWeatherMap current conditions — TODO: wire up /weather?q={location}."""

    dot_color = "#3cff5a"

    def __init__(self, api_key, location):
        self.name = "weather_%s" % location
        self.api_key = api_key
        self.location = location
        self.temp_c = None
        self.condition = None

    def update(self, now, session):
        # TODO: GET https://api.openweathermap.org/data/2.5/weather, parse temp + condition.
        pass

    def render(self, now):
        # TODO: return Text/Icon commands for temp + condition once update() is wired up.
        return []
