"""Tests for hardware.network with the board's modules replaced by stand-ins."""

import importlib
import sys

import pytest

from matrix_apps.core.http import throw_away


class OutOfRetries(Exception):
    """As in adafruit_requests: a plain Exception, which no app catches."""


@pytest.fixture
def network(mocker):
    names = ("adafruit_connection_manager", "adafruit_ntp", "adafruit_requests", "rtc", "socketpool", "wifi")
    modules = {name: mocker.MagicMock() for name in names}
    modules["adafruit_requests"].OutOfRetries = OutOfRetries
    modules["adafruit_connection_manager"].get_connection_manager.return_value.managed_socket_count = 2
    mocker.patch.dict(sys.modules, modules)
    sys.modules.pop("matrix_apps.hardware.network", None)
    yield importlib.import_module("matrix_apps.hardware.network")
    # patch.dict puts sys.modules back, but the import also set the module as an attribute of its package.
    del sys.modules["matrix_apps.hardware"].network


@pytest.mark.parametrize("url", ["https://api.tfl.gov.uk/x", "https://api.example.com/x"])
@pytest.mark.parametrize("error", [OutOfRetries("Repeated socket failures"), RuntimeError("no data from socket")])
def test_a_lost_connection_reaches_the_apps_as_an_oserror(network, error, url):
    network.adafruit_requests.Session.return_value.get.side_effect = error
    with pytest.raises(OSError, match=str(error)):
        network.get_requests_session().get(url)


def test_a_failed_request_closes_the_sockets_of_the_sessions_pool(network):
    network.adafruit_requests.Session.return_value.get.side_effect = OSError("timed out")
    with pytest.raises(OSError, match="timed out"):
        network.get_requests_session().get("https://api.example.com/x")
    pool = network.adafruit_requests.Session.call_args.args[0]
    network.adafruit_connection_manager.connection_manager_close_all.assert_called_once_with(pool)


def test_the_librarys_loop_that_can_freeze_the_board_is_replaced(network):
    network.get_requests_session()
    assert network.adafruit_requests.Response._throw_away is throw_away


def test_the_connections_reported_are_those_the_library_holds_for_the_sessions_pool(network):
    assert network.get_requests_session().connections() == {"open": 2, "peak": 0}
    pool = network.adafruit_requests.Session.call_args.args[0]
    network.adafruit_connection_manager.get_connection_manager.assert_called_with(pool)
