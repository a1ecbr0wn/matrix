from ..core.clock import datetime, timedelta, to_local
from ..core.clock import timezone as dt_timezone
from ..core.draw_commands import EMPTY_FRAME, AppFrame
from ..core.http import build_url
from ..core.layout import ROW1_Y, ROW2_Y
from ..core.log import FetchReport
from ..core.marquee import ScrollingRow
from ..core.pixel_icons import centered_icon
from ..core.time_format import format_hh_mm, weekday_abbreviation
from .base import App

# TheSportsDB's free API is reported to allow about 30 requests a minute, so idle polling is hourly and only a match
# in play is polled closely, which is plenty for one entry on a match day.
FIXTURE_REFRESH_INTERVAL = timedelta(hours=1)
LIVE_REFRESH_INTERVAL = timedelta(minutes=2)
# After kickoff, how long a fixture the API still reports as unstarted is polled at
# the live rate, expecting its status to flip; beyond this it drops back to the idle rate.
KICKOFF_GRACE = timedelta(minutes=30)
# A fixture the API reports as live is polled at the live rate until this long after
# kickoff, so a status that never updates cannot be polled closely all day.
MAX_MATCH_DURATION = timedelta(hours=3)

# How long a finished result stays on screen before the row goes blank.
RESULT_LINGER = timedelta(hours=48)
# Beyond this, show the calendar date instead of a weekday name.
WEEKDAY_HORIZON = timedelta(days=6)

LIVE_STATUSES = {"1H", "HT", "2H", "ET", "BT", "P", "SUSP", "INT"}
FINISHED_STATUSES = {"FT", "AET", "PEN"}
NOT_STARTED_STATUSES = {"TBD", "NS"}

# TheSportsDB's public free key is part of the path; it needs no account.
API_BASE = "https://www.thesportsdb.com/api/v1/json/123/"


def _parse_kickoff(value):
    """Parse an ISO 8601 kickoff, such as TheSportsDB's "2026-11-21T15:00:00" (UTC), into an aware UTC datetime."""
    if not isinstance(value, str):
        raise TypeError("kickoff %r is not a timestamp" % (value,))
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


def _match_text(event):
    if event["strHomeTeam"] is None or event["strAwayTeam"] is None:
        raise ValueError("event has no team names")
    return ("%s VS %s" % (event["strHomeTeam"], event["strAwayTeam"])).upper()


def _goals(value):
    """A score as an int. TheSportsDB sends strings, and null before kickoff, which stays None."""
    return None if value is None else int(value)


class FootballApp(App):
    """Next fixture / live score for one configured team.

    Not tied to any specific team — any number of football instances, each with its
    own team_id/team_label/team_name, may be configured (config.json's `app` list,
    see Matrix Specification.md §7).

    Polls TheSportsDB's free API, which needs no account or key header; team_id is the team's TheSportsDB id.
    While idle, it polls hourly for the team's next event. While a
    fixture is in play, it polls every 2 minutes by event id: from kickoff while the API
    still reports it as not started (for up to KICKOFF_GRACE), and while it reports it as
    live (for up to MAX_MATCH_DURATION after kickoff). The first request is made as soon as
    kickoff has passed, rather than waiting out the hourly interval. Once the match is
    finished, or the window has passed, it returns to hourly polling. A response that is not a
    success is treated as a failed request and keeps the last known state.
    Note: this only tracks its own data — actually interrupting the cycle to show a
    live goal immediately (AppCycler.set_live_override) is a main-loop concern, not
    wired up here.

    The match itself is the small context row; the big row below it answers "when
    or how is it going" — kickoff time before the match, the score during it, and the
    result after the whistle. Whenever there's nothing worth showing — no fixture scheduled, the last result
    gone stale, or nothing fetched yet — the app drops out of the cycle entirely
    via has_content(), rather than take a slot to say nothing.
    """

    dot_color = "#3cff5a"

    def __init__(self, team_id, team_label, team_name, local_tz=None):
        self.name = "football_%s" % team_id
        self.team_id = team_id
        self.team_label = team_label
        self.team_name = team_name
        self.local_tz = local_tz
        self._report = FetchReport(self.name)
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
        self.scroll_rows = (self._match_row, self._detail_row)

    def _is_live(self):
        return self.status in LIVE_STATUSES

    def _in_play(self, now):
        """Whether the fixture is polled at the live rate.

        True when reported live less than MAX_MATCH_DURATION after kickoff, or still reported
        as not started within KICKOFF_GRACE after kickoff. False before kickoff or if kickoff is unknown.
        """
        if self.kickoff_utc is None:
            return False
        since_kickoff = now - self.kickoff_utc
        if since_kickoff < timedelta(0):
            return False
        if self._is_live():
            return since_kickoff < MAX_MATCH_DURATION
        return self.status in NOT_STARTED_STATUSES and since_kickoff < KICKOFF_GRACE

    def _fetch_due(self, now):
        """Whether an API request should be made at `now`."""
        if self._last_fetch is None or now < self._last_fetch:
            return True
        if self.kickoff_utc is not None and self._last_fetch < self.kickoff_utc <= now:
            # Kickoff has passed since the last request: don't wait out the idle interval.
            return True
        interval = LIVE_REFRESH_INTERVAL if self._in_play(now) else FIXTURE_REFRESH_INTERVAL
        return now - self._last_fetch >= interval

    def update(self, now, session):
        """Poll when _fetch_due says so. A non-200 response keeps the last fixture."""
        if session is None:
            return
        if not self._fetch_due(now):
            return
        self._last_fetch = now
        try:
            if self.fixture_id is not None and self._in_play(now):
                response = session.get(build_url(API_BASE + "lookupevent.php", {"id": self.fixture_id}))
            else:
                response = session.get(build_url(API_BASE + "eventsnext.php", {"id": self.team_id}))
            try:
                status = response.status_code
                data = response.json() if status == 200 else None
            finally:
                response.close()
            if status != 200:
                self._report.report("HTTP %d" % status)
                return
            events = data["events"]
            if not events:
                # The API answered, and there simply is no event: no upcoming fixture.
                self.no_fixtures = True
                self._forget_fixture()
                self._report.report("ok")
                return
            event = events[0]
            # Everything is read before anything is stored, so an event that is incomplete or malformed
            # (a ValueError, KeyError or TypeError below) leaves the last good state untouched.
            fixture_id = event["idEvent"]
            fixture_status = event["strStatus"]
            if fixture_id is None or fixture_status is None:
                raise ValueError("event has no id or status")
            match = _match_text(event)
            home_goals = _goals(event["intHomeScore"])
            away_goals = _goals(event["intAwayScore"])
            kickoff_utc = _parse_kickoff(event["strTimestamp"])
            self.no_fixtures = False
            self.fixture_id = fixture_id
            self.status = fixture_status
            self.match = match
            self.home_goals = home_goals
            self.away_goals = away_goals
            self.kickoff_utc = kickoff_utc
            self._report.report("ok")
        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
            # Network/API hiccup on a home LAN device — keep showing the last
            # known fixture (or the "no data" marquee) rather than crash the
            # render loop; retried next refresh interval.
            self._report.report_error(error)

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
