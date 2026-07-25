from .base import App


class TrainsApp(App):
    """National Rail service status — TODO: wire up National Rail Enquiries feed."""

    dot_color = "#3cff5a"

    def __init__(self, api_key, from_station, to_station):
        self.name = "trains_%s_%s" % (from_station, to_station)
        self.api_key = api_key
        self.from_station = from_station
        self.to_station = to_station
        self.status = None

    def update(self, now, session):
        # TODO: fetch service status for from_station -> to_station, map to GOOD/MINOR/SEVERE.
        pass

    def render(self, now):
        # TODO: return Text commands for route names + scrolling status once update() is wired up.
        return []
