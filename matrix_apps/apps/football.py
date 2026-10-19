from datetime import datetime, timedelta, timezone as dt_timezone

from ..core.draw_commands import AppFrame, EMPTY_FRAME
from ..core.layout import ROW1_Y, ROW2_Y
from ..core.marquee import ScrollingRow
from ..core.pixel_icons import centered_icon
from ..core.time_format import format_hh_mm, weekday_abbreviation
from ..core.timezone import to_local
from .base import App

FIXTURE_REFRESH_INTERVAL = timedelta(minutes=5)
LIVE_REFRESH_INTERVAL = timedelta(seconds=20)

# How long a finished result stays on screen before the row goes blank.
RESULT_LINGER = timedelta(hours=48)
# Beyond this, show the calendar date instead of a weekday name.
WEEKDAY_HORIZON = timedelta(days=6)

LIVE_STATUSES = {"1H", "HT", "2H", "ET", "BT", "P", "SUSP", "INT"}
FINISHED_STATUSES = {"FT", "AET", "PEN"}

API_BASE = "https://api-football-v1.p.rapidapi.com/v3/fixtures"


def _parse_kickoff(value):
    """Parse API-Football's ISO 8601 kickoff into an aware UTC datetime."""
    date_part, _, time_part = value.partition("T")
    year, month, day = [int(part) for part in date_part.split("-")]
    hour, minute = int(time_part[0:2]), int(time_part[3:5])
    utc = datetime(year, month, day, hour, minute, tzinfo=dt_timezone.utc)
    # Trailing "+HH:MM"/"-HH:MM" offset, if any ("Z"/absent means UTC already).
    sign_index = max(time_part.find("+", 5), time_part.find("-", 5))
    if sign_index > 0:
        offset = timedelta(
            hours=int(time_part[sign_index + 1 : sign_index + 3]),
            minutes=int(time_part[sign_index + 4 : sign_index + 6]),
        )
        utc = utc - offset if time_part[sign_index] == "+" else utc + offset
    return utc


def _match_text(fixture_data):
    home = fixture_data["teams"]["home"]["name"]
    away = fixture_data["teams"]["away"]["name"]
    return ("%s VS %s" % (home, away)).upper()


class FootballApp(App):
    """Next fixture / live score for one configured team.

    Not tied to any specific team — any number of football instances, each with its
    own team_id/team_label/team_name, may be configured (config.json's `cycle` list,
    see Matrix Specification.md §7).

    Polls the next-fixture endpoint on a slow interval normally; once that fixture's
    status goes live, switches to polling it by fixture id on a much shorter interval
    for fresher scores, then falls back to the slow interval again once it's finished.
    Note: this only tracks its own data — actually interrupting the cycle to show a
    live goal immediately (AppCycler.set_live_override) is a main-loop concern, not
    wired up here.

    The match itself is the small context row; the big row below it answers "when
    or how is it going" — kickoff time before the match, the score during it, the
    Whenever there's nothing worth showing — no fixture scheduled, the last result
    gone stale, or nothing fetched yet — the app drops out of the cycle entirely
    via has_content(), rather than take a slot to say nothing.
    """

    dot_color = "#3cff5a"

    def __init__(self, api_key, team_id, team_label, team_name, local_tz=None):
        self.name = "football_%s" % team_id
        self.api_key = api_key
        self.team_id = team_id
        self.team_label = team_label
        self.team_name = team_name
        self.local_tz = local_tz
        self.fixture_id = None
        self.status = None
        self.match = None
        self.kickoff_utc = None
        self.home_goals = None
        self.away_goals = None
        # True once the API has actually told us there's no upcoming fixture,
        # as opposed to simply not having fetched one yet.
        self.no_fixtures = False
        self._last_fetch = None
        self._match_row = ScrollingRow(ROW1_Y, color="#a0a0a0", size="small")
        self._detail_row = ScrollingRow(ROW2_Y, color="#3cff5a", size="large")

    def _is_live(self):
        return self.status in LIVE_STATUSES

    def update(self, now, session):
        if session is None:
            return
        interval = LIVE_REFRESH_INTERVAL if self._is_live() else FIXTURE_REFRESH_INTERVAL
        if self._last_fetch is not None and now - self._last_fetch < interval:
            return
        self._last_fetch = now
        headers = {"x-rapidapi-key": self.api_key}
        try:
            if self._is_live() and self.fixture_id is not None:
                response = session.get(API_BASE, params={"id": self.fixture_id}, headers=headers)
            else:
                response = session.get(API_BASE, params={"team": self.team_id, "next": "1"}, headers=headers)
            try:
                data = response.json()
            finally:
                response.close()
            fixtures = data["response"]
            if not fixtures:
                # The API answered, and there simply is no next fixture.
                self.no_fixtures = True
                self._forget_fixture()
                return
            fixture_data = fixtures[0]
            self.no_fixtures = False
            self.fixture_id = fixture_data["fixture"]["id"]
            self.status = fixture_data["fixture"]["status"]["short"]
            self.match = _match_text(fixture_data)
            self.home_goals = fixture_data["goals"]["home"]
            self.away_goals = fixture_data["goals"]["away"]
            self.kickoff_utc = _parse_kickoff(fixture_data["fixture"]["date"])
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            # Network/API hiccup on a home LAN device — keep showing the last
            # known fixture (or the "no data" marquee) rather than crash the
            # render loop; retried next refresh interval.
            pass

    def _forget_fixture(self):
        self.fixture_id = None
        self.status = None
        self.match = None
        self.kickoff_utc = None
        self.home_goals = None
        self.away_goals = None

    def has_content(self, now):
        if self.status is None or self.match is None:
            # No fixture confirmed, or nothing fetched yet — either way there
            # is nothing to say, so take no slot at all.
            return False
        return self._detail_text(now) is not None

    def render(self, now):
        icon = centered_icon("football", "#3cff5a")
        if not self.has_content(now):
            # The cycler skips contentless apps, so this is only reachable
            # defensively (e.g. a live override) — show nothing rather than
            # an empty-looking frame.
            return EMPTY_FRAME
        rows = [self._match_row.render(self.match)]
        detail = self._detail_text(now)
        if detail is not None:
            rows.append(self._detail_row.render(detail))
        return AppFrame(icon=icon, rows=rows)

    def _score(self):
        return "%d-%d" % (self.home_goals or 0, self.away_goals or 0)

    def _detail_text(self, now):
        """The big row's text, or None to leave it blank."""
        if self._is_live():
            return self._score()
        if self.status in FINISHED_STATUSES:
            # Keep the result up briefly after the whistle, then go quiet
            # rather than leaving a stale scoreline on the wall for days.
            if self.kickoff_utc is not None and now - self.kickoff_utc > RESULT_LINGER:
                return None
            return "FINISHED : %s" % self._score()
        return self._kickoff_text(now)

    def _kickoff_text(self, now):
        if self.kickoff_utc is None:
            return None
        # Shown on the display's own timezone so kickoff matches the clock
        # in the corner, rather than the API's UTC.
        local = to_local(self.kickoff_utc, self.local_tz) if self.local_tz else self.kickoff_utc
        time_text = format_hh_mm(local)
        if self.kickoff_utc - now > WEEKDAY_HORIZON:
            # Far enough out that a weekday name alone would be ambiguous.
            return "%02d/%02d %s" % (local.day, local.month, time_text)
        return "%s %s" % (weekday_abbreviation(local), time_text)
