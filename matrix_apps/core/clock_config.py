from collections import namedtuple

from .clock import check_timezone

ClockConfig = namedtuple("ClockConfig", ["tz", "label"])


def load_local_clock(config):
    """Build the display's ClockConfig from config["local_clock"], checking tz with check_timezone.

    Raises ValueError for an unknown timezone and KeyError for a missing tz or label.
    """
    local_clock = config["local_clock"]
    return ClockConfig(
        tz=check_timezone(local_clock["tz"]),
        label=local_clock["label"],
    )
