"""The one place that picks the datetime implementation and knows about timezones.

CircuitPython has no `datetime` or `zoneinfo`. adafruit_datetime has no astimezone() or datetime.tzname(), and its
now(tz) and fromtimestamp(tz) raise NotImplementedError, so "now" and local time are built here from plain datetime
arithmetic.
"""

import time

try:
    from datetime import datetime, timedelta, timezone
except ImportError:
    from adafruit_datetime import datetime, timedelta, timezone

# time.gmtime does not exist on CircuitPython; its time.localtime has no timezone and the RTC holds UTC.
_gmtime = getattr(time, "gmtime", time.localtime)

# name: (standard UTC offset in minutes, standard abbreviation, daylight abbreviation, daylight-saving rule).
# Rules: None (no daylight saving), "EU", "US", "AU" (southern hemisphere); see _is_dst. They are today's rules,
# so dates before the last change to each (US 2007, AU 2008, EU 1996) convert wrongly.
ZONES = {
    "UTC": (0, "UTC", None, None),
    "Europe/London": (0, "GMT", "BST", "EU"),
    "Europe/Paris": (60, "CET", "CEST", "EU"),
    "Europe/Berlin": (60, "CET", "CEST", "EU"),
    "America/New_York": (-300, "EST", "EDT", "US"),
    "America/Chicago": (-360, "CST", "CDT", "US"),
    "America/Denver": (-420, "MST", "MDT", "US"),
    "America/Los_Angeles": (-480, "PST", "PDT", "US"),
    "Asia/Tokyo": (540, "JST", None, None),
    "Asia/Dubai": (240, "GST", None, None),
    "Asia/Kolkata": (330, "IST", None, None),
    "Asia/Singapore": (480, "SGT", None, None),
    "Asia/Hong_Kong": (480, "HKT", None, None),
    "Australia/Sydney": (600, "AEST", "AEDT", "AU"),
}


def now_utc():
    """The current time as an aware UTC datetime, to the second."""
    fields = _gmtime(time.time())
    return datetime(*fields[:6], tzinfo=timezone.utc)


def check_timezone(tz_name):
    """Return tz_name if to_local can convert to it, else raise ValueError naming it."""
    if tz_name not in ZONES:
        raise ValueError("Unknown timezone %r; supported: %s" % (tz_name, ", ".join(sorted(ZONES))))
    return tz_name


# Converting costs about 40 ms on the board (adafruit_datetime is pure Python), and the main loop converts the
# same second many times a frame, so recent results are kept: (zone, instant fields, offset) -> the result.
LOCAL_CACHE_SIZE = 16
_LOCAL_CACHE = {}


def to_local(dt, tz_name):
    """Convert an aware datetime in any timezone to an aware datetime in tz_name, for the same instant.

    The last LOCAL_CACHE_SIZE results are reused for an identical instant and zone.
    Raises ValueError for a naive datetime or an unknown timezone."""
    check_timezone(tz_name)
    offset = dt.utcoffset()
    if offset is None:
        raise ValueError("to_local needs an aware datetime, got %r" % (dt,))
    key = (
        tz_name,
        dt.year,
        dt.month,
        dt.day,
        dt.hour,
        dt.minute,
        dt.second,
        dt.microsecond,
        offset.days,
        offset.seconds,
    )
    result = _LOCAL_CACHE.get(key)
    if result is None:
        if len(_LOCAL_CACHE) >= LOCAL_CACHE_SIZE:
            _LOCAL_CACHE.clear()
        result = _LOCAL_CACHE[key] = _convert(dt, offset, tz_name)
    return result


def _convert(dt, offset, tz_name):
    standard, standard_name, daylight_name, _ = ZONES[tz_name]
    utc = (dt - offset).replace(tzinfo=timezone.utc)
    daylight = _is_dst(utc, tz_name)
    offset = timedelta(minutes=standard + (60 if daylight else 0))
    return (utc + offset).replace(tzinfo=timezone(offset, daylight_name if daylight else standard_name))


def _sunday(year, month, which):
    """Day of the month of a Sunday: which=1 is the first, 2 the second, -1 the last (March and October only)."""
    if which > 0:
        first = 1 + (6 - datetime(year, month, 1).weekday()) % 7
        return first + 7 * (which - 1)
    return 31 - (datetime(year, month, 31).weekday() + 1) % 7


def _change(year, month, which, hour, offset_minutes):
    """The UTC instant of a change at `hour` local time, `which` Sunday of `month`, in a zone at offset_minutes."""
    local = datetime(year, month, _sunday(year, month, which), hour, tzinfo=timezone.utc)
    return local - timedelta(minutes=offset_minutes)


def _is_dst(utc, tz_name):
    """Whether daylight saving is in force in tz_name at an aware UTC datetime."""
    standard, _, _, rule = ZONES[tz_name]
    year = utc.year
    if rule == "EU":  # 01:00 UTC, last Sunday of March to last Sunday of October
        return _change(year, 3, -1, 1, 0) <= utc < _change(year, 10, -1, 1, 0)
    if rule == "US":  # 02:00 local, second Sunday of March (standard time) to first Sunday of November (daylight)
        return _change(year, 3, 2, 2, standard) <= utc < _change(year, 11, 1, 2, standard + 60)
    if (
        rule == "AU"
    ):  # from 02:00 standard on the first Sunday of October to 03:00 daylight on the first Sunday of April
        return utc < _change(year, 4, 1, 2, standard) or utc >= _change(year, 10, 1, 2, standard)
    return False
