from ..core.clock import timedelta
from ..core.draw_commands import AppFrame, Text, centered_x
from ..core.http import build_url
from ..core.layout import MATRIX_WIDTH, ROW1_Y, ROW2_Y
from ..core.log import FetchReport
from ..core.marquee import NoDataMarquee
from ..core.pixel_icons import centered_icon
from .base import App

REFRESH_INTERVAL = timedelta(minutes=10)
NO_DATA_TEXT = "NO WEATHER DATA"

CONDITION_ICONS = {
    "Clear": "sun",
    "Clouds": "cloud",
    "Rain": "cloud_rain",
    "Drizzle": "cloud_rain",
    "Thunderstorm": "thunderstorm",
    "Snow": "cloud_snow",
    "Mist": "fog",
    "Fog": "fog",
    "Haze": "fog",
}


class WeatherApp(App):
    """OpenWeatherMap current conditions for a configured location."""

    dot_color = "#3cff5a"

    def __init__(self, api_key, location):
        self.name = "weather_%s" % location
        self.api_key = api_key
        self.location = location
        self.temp_c = None
        self.condition = None
        self._last_fetch = None
        self._report = FetchReport(self.name)
        self._no_data = NoDataMarquee(NO_DATA_TEXT)
        self.scroll_rows = (self._no_data.row,)

    def update(self, now, session):
        """Fetch the reading at most once per REFRESH_INTERVAL. A non-200 response keeps the previous reading."""
        if session is None:
            return
        if self._last_fetch is not None and now - self._last_fetch < REFRESH_INTERVAL:
            return
        self._last_fetch = now
        try:
            response = session.get(
                build_url(
                    "https://api.openweathermap.org/data/2.5/weather",
                    {"q": self.location, "appid": self.api_key, "units": "metric"},
                )
            )
            try:
                status = response.status_code
                data = response.json() if status == 200 else None
            finally:
                response.close()
            if status != 200:
                self._report.report("HTTP %d" % status)
                return
            self.temp_c = round(data["main"]["temp"])
            self.condition = data["weather"][0]["main"]
            self._report.report("ok")
        except (OSError, ValueError, KeyError, IndexError) as error:
            # Network/API hiccup on a home LAN device — keep showing the last
            # known reading (or the "N/A" placeholder) rather than crash the
            # render loop; retried next refresh interval.
            self._report.report_error(error)

    def render(self, now):
        if self.temp_c is None:
            return self._no_data.render()
        icon_name = CONDITION_ICONS.get(self.condition, "cloud")
        # House row pattern: small muted context on top, big green answer below.
        condition_text = (self.condition or "").upper()
        temp_text = "%d C" % self.temp_c
        return AppFrame(
            icon=centered_icon(icon_name, "#b4dcff"),
            rows=[
                Text(
                    x=centered_x(condition_text, "small", MATRIX_WIDTH),
                    y=ROW1_Y,
                    text=condition_text,
                    color="#a0a0a0",
                    size="small",
                ),
                Text(
                    x=centered_x(temp_text, "large", MATRIX_WIDTH),
                    y=ROW2_Y,
                    text=temp_text,
                    color="#3cff5a",
                    size="large",
                ),
            ],
        )
