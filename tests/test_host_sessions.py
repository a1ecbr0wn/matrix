import hashlib
import ssl

import pytest

from matrix_apps.core.http import HostSessions
from matrix_apps.hardware.tls_roots import GTS_ROOT_R1, GTS_ROOT_R4, HOST_ROOTS

TFL = "api.tfl.gov.uk"
RAIL_DATA = "api1.raildata.org.uk"


class FakeSession:
    def __init__(self, name):
        self.name = name
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return "response from %s" % self.name


def _sessions():
    default, tfl = FakeSession("default"), FakeSession("tfl")
    return HostSessions(default, {TFL: tfl}), default, tfl


def test_a_request_to_a_pinned_host_goes_to_that_hosts_session():
    sessions, default, tfl = _sessions()
    url = "https://api.tfl.gov.uk/Line/94/Arrivals/1"
    assert sessions.get(url) == "response from tfl"
    assert (tfl.calls, default.calls) == ([(url, {})], [])


def test_a_request_to_any_other_host_goes_to_the_default_session():
    sessions, default, tfl = _sessions()
    url = "https://api.openweathermap.org/data/2.5/weather"
    assert sessions.get(url) == "response from default"
    assert (default.calls, tfl.calls) == ([(url, {})], [])


def test_the_url_and_keyword_arguments_are_passed_through_unchanged():
    sessions, default, _ = _sessions()
    sessions.get("https://api.example.com/path?id=1", headers={"x-api-key": "k"})
    assert default.calls == [("https://api.example.com/path?id=1", {"headers": {"x-api-key": "k"}})]


@pytest.mark.parametrize(
    "url",
    [
        "https://api.tfl.gov.uk",
        "https://api.tfl.gov.uk/",
        "https://api.tfl.gov.uk:443/Line/x",
        "https://api.tfl.gov.uk?app_key=k",
        "https://api.tfl.gov.uk/Line/x?app_key=k&u=http://elsewhere.example/",
        "https://user@api.tfl.gov.uk/x",
        "https://API.TFL.GOV.UK/x",
    ],
)
def test_the_host_is_found_whatever_follows_it(url):
    sessions, default, tfl = _sessions()
    sessions.get(url)
    assert (tfl.calls, default.calls) == ([(url, {})], [])


@pytest.mark.parametrize(
    "url",
    [
        "https://notapi.tfl.gov.uk/x",
        "https://api.tfl.gov.uk.example.com/x",
        "https://example.com/api.tfl.gov.uk",
        "https://example.com/?host=api.tfl.gov.uk",
        "https://example.com/x@api.tfl.gov.uk",
    ],
)
def test_only_an_exact_host_match_is_routed_to_a_pinned_session(url):
    sessions, default, tfl = _sessions()
    sessions.get(url)
    assert (default.calls, tfl.calls) == ([(url, {})], [])


def test_a_session_without_pinned_hosts_uses_the_default_for_everything():
    default = FakeSession("default")
    HostSessions(default, {}).get("https://api.tfl.gov.uk/x")
    assert default.calls == [("https://api.tfl.gov.uk/x", {})]


def test_the_pinned_root_is_the_gts_root_r4_certificate():
    # A truncated or mistyped paste would not parse to this exact certificate (fingerprint from pki.goog).
    der = ssl.PEM_cert_to_DER_cert(GTS_ROOT_R4.strip())
    assert hashlib.sha256(der).hexdigest() == "349dfa4058c5e263123b398ae795573c4e1313c83fe68f93556cd5e8031b3c7d"


def test_the_gts_root_r1_certificate_is_the_one_google_publishes():
    der = ssl.PEM_cert_to_DER_cert(GTS_ROOT_R1.strip())
    assert hashlib.sha256(der).hexdigest() == "d947432abde7b7fa90fc2e6b59101b1280e0e1c7e4e40fa3c6887fff57a7f4cf"


def test_the_hosts_with_a_gts_chain_are_pinned_to_the_root_their_chain_ends_in():
    # Each sends a Google Trust Services chain cross-signed by GlobalSign, which the built-in bundle cannot verify.
    assert HOST_ROOTS == {TFL: GTS_ROOT_R4, "www.thesportsdb.com": GTS_ROOT_R4, RAIL_DATA: GTS_ROOT_R1}


def test_every_pinned_certificate_loads_into_an_ssl_context():
    # What the board does with each entry; a corrupted PEM fails here and not only on the board.
    for pem in HOST_ROOTS.values():
        ssl.create_default_context().load_verify_locations(cadata=pem)


class OutOfRetries(Exception):
    """Stands in for adafruit_requests.OutOfRetries, which is a plain Exception."""


@pytest.mark.parametrize("error", [OutOfRetries("Repeated socket failures"), RuntimeError("no data from socket")])
@pytest.mark.parametrize("url", ["https://api.tfl.gov.uk/x", "https://api.example.com/x"])
def test_the_librarys_own_network_errors_reach_the_caller_as_an_oserror(mocker, error, url):
    session = mocker.Mock()
    session.get.side_effect = error
    sessions = HostSessions(session, {TFL: session}, network_errors=(OutOfRetries, RuntimeError))
    with pytest.raises(OSError, match=str(error)):
        sessions.get(url)


def test_any_other_error_is_passed_on_unchanged(mocker):
    session = mocker.Mock()
    session.get.side_effect = KeyError("bug")
    with pytest.raises(KeyError):
        HostSessions(session, {}, network_errors=(OutOfRetries,)).get("https://api.example.com/x")


@pytest.mark.parametrize(
    "error", [OSError("timed out"), OutOfRetries("Repeated"), ValueError("bad status"), KeyError("x")]
)
def test_the_sockets_are_closed_after_any_failed_request(mocker, error):
    session, close_sockets = mocker.Mock(), mocker.Mock()
    session.get.side_effect = error
    sessions = HostSessions(session, {}, network_errors=(OutOfRetries,), close_sockets=close_sockets)
    with pytest.raises((OSError, ValueError, KeyError)):
        sessions.get("https://api.example.com/x")
    close_sockets.assert_called_once_with()


def test_the_sockets_stay_open_after_a_request_that_worked(mocker):
    close_sockets = mocker.Mock()
    HostSessions(FakeSession("default"), {}, close_sockets=close_sockets).get("https://api.example.com/x")
    close_sockets.assert_not_called()


def test_close_idle_closes_the_sockets_once_after_a_round_of_requests(mocker):
    close_sockets = mocker.Mock()
    sessions = HostSessions(FakeSession("default"), {TFL: FakeSession("tfl")}, close_sockets=close_sockets)
    sessions.close_idle()
    close_sockets.assert_not_called()  # nothing has been requested, as on most passes of the main loop
    sessions.get("https://api.example.com/x")
    sessions.get("https://api.tfl.gov.uk/x")
    sessions.close_idle()
    sessions.close_idle()
    close_sockets.assert_called_once_with()
    sessions.get("https://api.example.com/x")
    sessions.close_idle()
    assert close_sockets.call_count == 2
