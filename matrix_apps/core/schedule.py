from .clock import to_local

DAY_NAMES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


def _hour_in_window(hour, start_hour, end_hour):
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
    bounds are set. tz_name None reads now as passed. Raises ValueError if tz_name is set and now is naive.
    """
    now = _local(now, tz_name)
    if active_days:
        days = active_days if isinstance(active_days, (list, tuple)) else active_days.split(",")
        days = [d.strip() for d in days]
        if DAY_NAMES[now.weekday()] not in days:
            return False
    if active_start_hour is not None and active_end_hour is not None:
        if not _hour_in_window(now.hour, active_start_hour, active_end_hour):
            return False
    return True


def is_display_off(now, off_start_hour=None, off_end_hour=None, tz_name=None):
    """Whether the display is off at now, read in tz_name's local time.

    The off window is [off_start_hour, off_end_hour) and wraps past midnight when start > end. It is never active if
    either bound is None. tz_name None reads now as passed. Raises ValueError if tz_name is set and now is naive.
    """
    if off_start_hour is None or off_end_hour is None:
        return False
    return _hour_in_window(_local(now, tz_name).hour, off_start_hour, off_end_hour)
