from .base import App


class TubeApp(App):
    """TfL Line Status — TODO: wire up /Line/{lineId}/Status."""

    dot_color = "#3cff5a"

    def __init__(self, api_key, line_id):
        self.name = "tube_%s" % line_id
        self.api_key = api_key
        self.line_id = line_id
        self.status = None

    def update(self, now, session):
        # TODO: GET https://api.tfl.gov.uk/Line/{line_id}/Status, map to GOOD/MINOR/SEVERE.
        pass

    def render(self, now):
        # TODO: return Text commands for line name + scrolling status once update() is wired up.
        return []
