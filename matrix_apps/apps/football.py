from .base import App


class FootballApp(App):
    """Next fixture / live score for one configured team — TODO: wire up API-Football.

    Not tied to any specific team — any number of football instances, each with its
    own team_id/team_label/team_name, may be configured (config.json's `cycle` list,
    see Matrix Specification.md §7). Incoming live events must be matched by team_id
    since multiple instances share the same API-Football credential.
    """

    dot_color = "#3cff5a"

    def __init__(self, api_key, team_id, team_label, team_name):
        self.name = "football_%s" % team_id
        self.api_key = api_key
        self.team_id = team_id
        self.team_label = team_label
        self.team_name = team_name
        self.fixture = None
        self.live_score = None

    def update(self, now, session):
        # TODO: GET RapidAPI /fixtures?team={team_id}; poll /events for live goals
        # while a match is in progress (see spec §3 rate-limit strategy).
        pass

    def render(self, now):
        # TODO: return Text commands for fixture/scoreline once update() is wired up.
        return []
