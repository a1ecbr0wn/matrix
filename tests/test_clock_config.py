import pytest

from matrix_apps.core.clock_config import load_local_clock


def test_load_local_clock():
    config = {"local_clock": {"tz": "Europe/London", "label": "LDN"}}
    clock = load_local_clock(config)
    assert clock.tz == "Europe/London"
    assert clock.label == "LDN"


def test_load_local_clock_rejects_an_unknown_timezone():
    with pytest.raises(ValueError, match="Mars/Olympus"):
        load_local_clock({"local_clock": {"tz": "Mars/Olympus", "label": "MARS"}})
