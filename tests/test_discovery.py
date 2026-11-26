import pytest

from matrix_apps.core.config import DEFAULT_HOSTNAME, hostname_of
from matrix_apps.hardware.discovery import SERVICE_TYPE, start_mdns


class FakeServer:
    def __init__(self, radio, fail_on=None):
        self.radio = radio
        self.fail_on = fail_on
        self.services = []
        self._hostname = None
        self._instance_name = None

    @property
    def hostname(self):
        return self._hostname

    @hostname.setter
    def hostname(self, value):
        if self.fail_on == "hostname":
            raise RuntimeError("no")
        self._hostname = value

    @property
    def instance_name(self):
        return self._instance_name

    @instance_name.setter
    def instance_name(self, value):
        if self.fail_on == "instance_name":
            raise ValueError("no")
        self._instance_name = value

    def advertise_service(self, *, service_type, protocol, port):
        if self.fail_on == "service":
            raise RuntimeError("no")
        self.services.append((service_type, protocol, port))


class FakeMdns:
    def __init__(self, fail_on=None):
        self.fail_on = fail_on
        self.servers = []

    def Server(self, radio):
        if self.fail_on == "start":
            raise OSError("no")
        server = FakeServer(radio, self.fail_on)
        self.servers.append(server)
        return server


RADIO = object()


def test_the_board_advertises_its_hostname_instance_name_service_and_port():
    module, lines = FakeMdns(), []
    server = start_mdns(RADIO, "board-two", 5000, mdns_module=module, log=lines.append)
    assert server is module.servers[0] and server.radio is RADIO
    assert (server.hostname, server.instance_name) == ("board-two", "board-two")
    assert server.services == [("_matrix-display", "_tcp", 5000)]
    assert lines == ["mdns: board-two.local, service _matrix-display._tcp, port 5000"]


def test_the_service_type_is_the_one_the_spec_names():
    assert SERVICE_TYPE == "_matrix-display"


def test_another_port_is_advertised_as_given():
    module = FakeMdns()
    start_mdns(RADIO, "x", 8080, mdns_module=module, log=lambda line: None)
    assert module.servers[0].services == [("_matrix-display", "_tcp", 8080)]


@pytest.mark.parametrize("step", ["start", "hostname", "instance_name", "service"])
def test_a_step_that_fails_is_logged_with_its_name_and_the_start_carries_on(step):
    lines = []
    assert start_mdns(RADIO, "board", 5000, mdns_module=FakeMdns(fail_on=step), log=lines.append) is None
    assert lines == [f"mdns: not available ({step} failed)"]


def test_a_missing_module_is_logged_and_the_start_carries_on(mocker):
    mocker.patch.dict("sys.modules", {"mdns": None})
    lines = []
    assert start_mdns(RADIO, "board", 5000, log=lines.append) is None
    assert lines == ["mdns: not available (no mdns module)"]


def test_the_module_is_imported_when_none_is_given(mocker):
    module = FakeMdns()
    mocker.patch.dict("sys.modules", {"mdns": module})
    assert start_mdns(RADIO, "board", 5000, log=lambda line: None) is module.servers[0]


def test_the_default_hostname_is_matrix_display_and_the_configured_one_wins():
    assert DEFAULT_HOSTNAME == "matrix-display"
    assert hostname_of({}) == "matrix-display"
    assert hostname_of({"hostname": ""}) == "matrix-display"
    assert hostname_of({"hostname": "kitchen"}) == "kitchen"
