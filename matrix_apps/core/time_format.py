WEEKDAY_NAMES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


def format_hh_mm(dt, colon_visible=True):
    separator = ":" if colon_visible else " "
    return f"{dt.hour:02d}{separator}{dt.minute:02d}"


def weekday_abbreviation(dt):
    return WEEKDAY_NAMES[dt.weekday()]


def colon_visible(second):
    """Blink once per second: colon on during even seconds, off during odd."""
    return second % 2 == 0
