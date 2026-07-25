from collections import namedtuple

ClockConfig = namedtuple("ClockConfig", ["tz", "label"])


def load_local_clock(config):
    local_clock = config["local_clock"]
    return ClockConfig(
        tz=local_clock["tz"],
        label=local_clock["label"],
    )
