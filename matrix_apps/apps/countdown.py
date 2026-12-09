from ..core.clock import datetime, to_local
from ..core.draw_commands import EMPTY_FRAME, AppFrame
from ..core.layout import ROW1_Y, ROW2_Y
from ..core.marquee import ScrollingRow
from ..core.pixel_icons import centered_icon
from .base import App

# A year that has a 29 February, used to check that a yearly "02-29" is a real date.
_LEAP_YEAR = 2000


def is_leap_year(year):
    """Whether year is a leap year in the Gregorian calendar (every 4th year, except centuries not divisible by 400)."""
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _digits(text, length):
    """text as an int if it is exactly `length` ASCII digits, else None."""
    if len(text) != length or not all("0" <= char <= "9" for char in text):
        return None
    return int(text)


def _parse_event(index, event):
    """Check one configured event and return (name, year, month, day); year is None for a yearly event.

    Raises ValueError, naming the event, for a missing or empty name, a date that is not a string of the form
    MM-DD (yearly) or YYYY-MM-DD (once), or a date that does not exist, such as 02-30 or 2027-02-29.
    """
    if not isinstance(event, dict):
        raise ValueError(  # noqa: TRY004 - callers catch ValueError
            "countdown event %d is not an object: %r" % (index + 1, event)
        )
    name = event.get("name")
    date = event.get("date")
    label = "countdown event %d (%s)" % (
        index + 1,
        name if isinstance(name, str) and name else date,
    )
    if not isinstance(name, str) or not name.strip():
        raise ValueError("%s needs a name" % label)
    if not isinstance(date, str):
        raise ValueError(  # noqa: TRY004 - callers catch ValueError
            "%s needs a date such as '12-25' or '2027-07-10'" % label
        )
    parts = date.split("-")
    if len(parts) == 2:
        year, month, day = None, _digits(parts[0], 2), _digits(parts[1], 2)
    elif len(parts) == 3:
        year, month, day = (
            _digits(parts[0], 4),
            _digits(parts[1], 2),
            _digits(parts[2], 2),
        )
        if year is None:
            month = None
    else:
        month = day = None
    if month is None or day is None:
        raise ValueError(
            "%s has date %r; use MM-DD for a yearly event or YYYY-MM-DD for one that happens once" % (label, date)
        )
    try:
        datetime(_LEAP_YEAR if year is None else year, month, day)
    except ValueError:
        raise ValueError("%s has date %r, which does not exist" % (label, date))
    return name, year, month, day


class CountdownApp(App):
    """Days until the next of a list of events, and "Today is ..." on the day.

    An event is a name and a date: MM-DD for one that happens every year, YYYY-MM-DD for one that happens once.
    The count is of whole days on the local clock's date, so it changes at local midnight. A yearly event on
    29 February occurs only in a leap year; in any other year it is not counted down to at all. The app needs
    no network and no key, and drops out of the cycle when no event is upcoming.
    """

    dot_color = "#3cff5a"

    def __init__(self, events, local_tz=None):
        """Create the app for a list of {"name", "date"} events and the local clock's timezone name.

        Raises ValueError if events is not a non-empty list or an event is invalid (see _parse_event).
        """
        if not isinstance(events, list) or not events:
            raise ValueError("countdown needs an 'events' list with at least one event")
        self.name = "countdown"
        self.events = [_parse_event(index, event) for index, event in enumerate(events)]
        self.local_tz = local_tz
        self._cached_date = None
        self._cached_result = None
        self._first_row = ScrollingRow(ROW1_Y, color="#a0a0a0", size="small")
        self._second_row = ScrollingRow(ROW2_Y, color="#3cff5a", size="large")
        self.scroll_rows = (self._first_row, self._second_row)

    def _days_until(self, event, today):
        """Whole days from today (a midnight datetime) to the event's next occurrence, or None if it has none."""
        _, year, month, day = event
        if year is not None:
            years = (year,)
        elif month == 2 and day == 29:
            # Only this year: in any year that is not a leap year the event is not shown, and a leap year
            # after this one is not counted down to.
            years = (today.year,) if is_leap_year(today.year) else ()
        else:
            years = (today.year, today.year + 1)
        for candidate_year in years:
            days = (datetime(candidate_year, month, day) - today).days
            if days >= 0:
                return days
        return None

    def next_event(self, now):
        """(name, days) of the nearest upcoming event on the local date at `now`, or None if there is none.

        days is 0 on the day itself. Of two events on the same day the one listed first wins.
        """
        local = to_local(now, self.local_tz) if self.local_tz else now
        date = (local.year, local.month, local.day)
        if date != self._cached_date:
            today = datetime(*date)
            best = None
            for event in self.events:
                days = self._days_until(event, today)
                if days is not None and (best is None or days < best[1]):
                    best = (event[0], days)
            self._cached_date = date
            self._cached_result = best
        return self._cached_result

    def update(self, now, session):
        """Nothing to fetch: the answer is computed from the clock whenever it is needed."""

    def has_content(self, now):
        """False when no event is upcoming, so the app drops out of the cycle until one is."""
        return self.next_event(now) is not None

    def render(self, now):
        """The calendar icon, with the context on the first row and the answer large on the second.

        Before the day: "UNTIL <NAME>" and "<N> DAYS". On the day: "TODAY IS" and "<NAME>".
        Returns EMPTY_FRAME if no event is upcoming.
        """
        upcoming = self.next_event(now)
        if upcoming is None:
            return EMPTY_FRAME
        name, days = upcoming
        name = name.upper()
        if days == 0:
            first, second = "TODAY IS", name
        else:
            first, second = (
                "UNTIL " + name,
                "%d %s" % (days, "DAY" if days == 1 else "DAYS"),
            )
        return AppFrame(
            icon=centered_icon("calendar", self.dot_color),
            rows=[self._first_row.render(first), self._second_row.render(second)],
        )
