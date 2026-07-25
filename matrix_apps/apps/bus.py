from .base import App


class BusApp(App):
    """TfL bus arrivals — TODO: wire up TfL Unified API /StopPoint/{id}/Arrivals."""

    dot_color = "#3cff5a"

    def __init__(self, api_key, stop_id):
        self.name = "bus_%s" % stop_id
        self.api_key = api_key
        self.stop_id = stop_id
        self.arrivals = []

    def update(self, now, session):
        # TODO: GET https://api.tfl.gov.uk/StopPoint/{stop_id}/Arrivals, parse
        # into [(route, minutes)], keep the two soonest.
        pass

    def render(self, now):
        # TODO: return Text commands for the two soonest arrivals once update() is wired up.
        return []
