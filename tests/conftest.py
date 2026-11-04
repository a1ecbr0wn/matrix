import os
import sys

import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def pytest_addoption(parser):
    parser.addoption(
        "--datetime",
        choices=("stdlib", "adafruit"),
        default="stdlib",
        help="datetime implementation the suite runs against: the standard library, or the board's adafruit_datetime",
    )


def pytest_configure(config):
    # Swapped in before any test module is collected, so `from datetime import ...` in the code and the tests
    # gets adafruit_datetime, the way the board's own imports resolve. It is global: anything else that imports
    # datetime afterwards gets it too, which is acceptable for a development-only option.
    if config.getoption("--datetime") == "adafruit":
        import adafruit_datetime

        sys.modules["datetime"] = adafruit_datetime


@pytest.fixture
def stdlib_datetime(request):
    """Skip under --datetime=adafruit, which has no astimezone() for zoneinfo comparisons."""
    if request.config.getoption("--datetime") == "adafruit":
        pytest.skip("needs the standard library's datetime")
