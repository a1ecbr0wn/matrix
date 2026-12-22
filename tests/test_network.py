"""Tests for hardware.network with the board's modules replaced by stand-ins."""

import importlib
import sys

import pytest


class OutOfRetries(Exception):
    """As in adafruit_requests: a plain Exception, which no app catches."""


@pytest.fixture
def network(mocker):
    names = ("adafruit_connection_manager", "adafruit_ntp", "adafruit_requests", "rtc", "socketpool", "wifi")
    modules = {name: mocker.MagicMock() for name in names}
    modules["adafruit_requests"].OutOfRetries = OutOfRetries
    mocker.patch.dict(sys.modules, modules)
    sys.modules.pop("matrix_apps.hardware.network", None)
    # patch.dict puts sys.modules back afterwards, so no other test sees this copy.
    return importlib.import_module("matrix_apps.hardware.network")


@pytest.mark.parametrize("url", ["https://api.tfl.gov.uk/x", "https://api.example.com/x"])
@pytest.mark.parametrize("error", [OutOfRetries("Repeated socket failures"), RuntimeError("no data from socket")])
def test_a_lost_connection_reaches_the_apps_as_an_oserror(network, error, url):
    network.adafruit_requests.Session.return_value.get.side_effect = error
    with pytest.raises(OSError, match=str(error)):
        network.get_requests_session().get(url)
