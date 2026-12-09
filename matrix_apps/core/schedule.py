from .clock import to_local
from .color_order import check_brightness

DAY_NAMES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


def _hour_in_window(hour, start_hour, end_hour):
    """Whether hour is in [start_hour, end_hour), wrapping past midnight when start_hour > end_hour; equal bounds are
    empty."""
    if start_hour <= end_hour:
        return start_hour <= hour < end_hour
    return hour >= start_hour or hour < end_hour


def _local(now, tz_name):
    """now as the wall clock in tz_name; schedules are written in the display's local time. None leaves now as is."""
    return now if tz_name is None else to_local(now, tz_name)


def is_app_active(now, active_days=None, active_start_hour=None, active_end_hour=None, tz_name=None):
    """Whether an app's day and hour window admits now, read in tz_name's local time.

    active_days is a list or comma-separated string of DAY_NAMES entries; None or empty allows every day. The hour
    window is [active_start_hour, active_end_hour) and wraps past midnight when start > end; it is ignored unless both
    bounds are set. tz_name None reads now as passed. Raises ValueError for an unknown tz_name, or a naive now when
    tz_name is set.
    """
    now = _local(now, tz_name)
    if active_days:
        days = active_days if isinstance(active_days, (list, tuple)) else active_days.split(",")
        days = [d.strip() for d in days]
        if DAY_NAMES[now.weekday()] not in days:
            return False
    if active_start_hour is None or active_end_hour is None:
        return True
    return _hour_in_window(now.hour, active_start_hour, active_end_hour)


def is_display_off(now, off_start_hour=None, off_end_hour=None, tz_name=None):
    """Whether the display is off at now, read in tz_name's local time.

    The off window is [off_start_hour, off_end_hour) and wraps past midnight when start > end. It is never active if
    either bound is None. tz_name None reads now as passed. Raises ValueError for an unknown tz_name, or a naive now
    when tz_name is set, once both bounds are set.
    """
    if off_start_hour is None or off_end_hour is None:
        return False
    return _hour_in_window(_local(now, tz_name).hour, off_start_hour, off_end_hour)


def _minutes(text, name):
    """Minutes since midnight for an "HH:MM" string (00-23 hours, 00-59 minutes), else ValueError naming
    display.night's `name`."""
    parts = text.split(":") if isinstance(text, str) else []
    if (
        len(parts) != 2
        or len(parts[0]) != 2
        or len(parts[1]) != 2
        or any(c not in "0123456789" for c in parts[0] + parts[1])
    ):
        raise ValueError(f"display.night {name} {text!r} is not a time as HH:MM")
    hour, minute = int(parts[0]), int(parts[1])
    if hour > 23 or minute > 59:
        raise ValueError(f"display.night {name} {text!r} is not a time as HH:MM")
    return hour * 60 + minute


def check_night(night):
    """Return (start_minutes, end_minutes, brightness) for a display.night entry, or None if there is none.

    The entry is {"start": "HH:MM", "end": "HH:MM", "brightness": 0.0 to 1.0}, local times on a 24 hour clock.
    Raises ValueError naming display.night for anything else.
    """
    if night is None:
        return None
    if not isinstance(night, dict) or "start" not in night or "end" not in night or "brightness" not in night:
        raise ValueError(f"display.night {night!r} needs start, end and brightness")
    try:  # re-raised so the message names display.night rather than display.brightness
        brightness = check_brightness(night["brightness"])
    except ValueError:
        raise ValueError(f"display.night brightness {night['brightness']!r} is not a number from 0.0 to 1.0")
    return _minutes(night["start"], "start"), _minutes(night["end"], "end"), brightness


def is_night(now, night, tz_name=None):
    """Whether night mode is on at now, read in tz_name's local time, for a window from check_night.

    The window is [start, end) in minutes since midnight and wraps past midnight when start > end. A start equal
    to the end is an empty window, and None is no window. The off window wins over night: hardware.renderer checks
    is_display_off first. Raises ValueError for an unknown tz_name, or a naive now when tz_name is set, if night is set.
    """
    if night is None:
        return False
    start, end, _ = night
    local = _local(now, tz_name)
    minute = local.hour * 60 + local.minute
    if start <= end:
        return start <= minute < end
    return minute >= start or minute < end
