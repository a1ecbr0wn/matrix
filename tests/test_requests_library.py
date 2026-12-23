"""Tests of the change made to adafruit_requests, run against the real library with a socket that answers from memory."""

import adafruit_connection_manager
import adafruit_requests
import pytest

from matrix_apps.core.http import HostSessions, throw_away

HEADERS = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"


class FakeSocket:
    """Gives out `data`, at most `step` bytes at a time, then nothing, as a socket the server has closed does."""

    def __init__(self, data, step=1000):
        self.data = data
        self.step = step
        self.empty_reads = 0

    def connect(self, address):
        pass

    def settimeout(self, seconds):
        pass

    def send(self, data):
        return len(data)

    def recv_into(self, buffer, size=0):
        size = min(size or len(buffer), len(self.data), self.step)
        if size == 0:
            self.empty_reads += 1
            assert self.empty_reads < 100, "endless loop on a closed socket"
        buffer[:size] = self.data[:size]
        self.data = self.data[size:]
        return size

    def close(self):
        pass


class FakePool:
    SOCK_STREAM = 1

    def __init__(self, socket):
        self._socket = socket

    def getaddrinfo(self, host, port, *_args):
        return [(2, 1, 6, "", (host, port))]

    def socket(self, *_args):
        return self._socket


@pytest.fixture(autouse=True)
def patched_library(monkeypatch):
    monkeypatch.setattr(adafruit_requests.Response, "_throw_away", throw_away)


def _get(body, step=1000):
    return adafruit_requests.Session(FakePool(FakeSocket(HEADERS + body, step))).get("http://example.com/x")


@pytest.mark.parametrize("body", [b"5\r\nhello", b"5\r\nhello\r"], ids=["before the line end", "in the line end"])
def test_a_connection_closed_after_a_chunk_is_an_oserror(body):
    with pytest.raises(OSError, match="closed"):
        _ = _get(body).content


@pytest.mark.parametrize("step", [1, 3, 1000])
def test_a_complete_chunked_answer_is_read_whole(step):
    long = b"x" * 100
    body = b"5\r\nhello\r\n64\r\n" + long + b"\r\n0\r\n\r\n"
    assert _get(body, step).content == b"hello" + long


@pytest.mark.parametrize("count", [1, 32, 33, 100])
def test_exactly_the_asked_for_bytes_are_thrown_away(count):
    response = _get(b"")
    response.socket.data = b"-" * count + b"next"
    throw_away(response, count)
    assert response.socket.data == b"next"


def test_bytes_already_read_with_the_headers_count_towards_those_thrown_away():
    response = _get(b"")
    response._receive_buffer[:3] = b"---"
    response._received_length = 3
    response.socket.data = b"--next"
    throw_away(response, 5)
    assert response.socket.data == b"next"


class CountingPool(FakePool):
    """Makes a new socket for each connection and keeps the ones that are open."""

    def __init__(self, answer, step=1000):
        self.answer = answer
        self.step = step
        self.open = []
        self.made = 0

    def socket(self, *_args):
        socket = FakeSocket(self.answer, self.step)
        socket.close = lambda: self.open.remove(socket)
        self.open.append(socket)
        self.made += 1
        return socket


def _sessions(pool):
    return HostSessions(
        adafruit_requests.Session(pool),
        {"pinned.example.com": adafruit_requests.Session(pool)},
        network_errors=(adafruit_requests.OutOfRetries, RuntimeError),
        close_sockets=lambda: adafruit_connection_manager.connection_manager_close_all(pool),
        count_sockets=lambda: adafruit_connection_manager.get_connection_manager(pool).managed_socket_count,
    )


HOSTS = ("a.example.com", "b.example.com", "pinned.example.com")


def test_the_library_keeps_a_socket_for_each_host_until_close_idle():
    pool = CountingPool(HEADERS + b"5\r\nhello\r\n0\r\n\r\n")
    sessions = _sessions(pool)
    for made in (3, 6):  # the second round has to connect again
        for host in HOSTS:
            response = sessions.get(f"http://{host}/x")
            assert response.content == b"hello"
            response.close()
        assert len(pool.open) == 3
        sessions.close_idle()
        assert pool.open == []
        assert pool.made == made


def test_requests_to_one_host_in_a_round_share_a_socket():
    answer = HEADERS + b"5\r\nhello\r\n0\r\n\r\n"
    pool = CountingPool(answer * 2, step=1)  # a byte at a time, so the first answer's reader takes none of the second
    sessions = _sessions(pool)
    for _ in range(2):
        response = sessions.get("http://a.example.com/x")
        assert response.content == b"hello"
        response.close()
    assert pool.made == 1


def test_close_idle_closes_the_socket_of_an_answer_that_could_not_be_read():
    pool = CountingPool(HEADERS + b"5\r\nhello")
    sessions = _sessions(pool)
    response = sessions.get("http://a.example.com/x")
    with pytest.raises(OSError, match="closed"):
        _ = response.content
    response.close()
    sessions.close_idle()
    assert pool.open == []


def test_no_socket_is_left_open_after_a_failed_request():
    pool = CountingPool(b"")
    sessions = _sessions(pool)
    with pytest.raises(OSError, match="OutOfRetries"):
        sessions.get("http://a.example.com/x")
    sessions.close_idle()
    assert pool.open == []


def test_the_open_and_peak_connections_are_counted():
    pool = CountingPool(HEADERS + b"5\r\nhello\r\n0\r\n\r\n")
    sessions = _sessions(pool)
    assert sessions.connections() == {"open": 0, "peak": 0}
    for host in HOSTS:
        sessions.get(f"http://{host}/x").close()
    assert sessions.connections() == {"open": 3, "peak": 3}
    sessions.close_idle()
    assert sessions.connections() == {"open": 0, "peak": 3}
    assert sessions.take_recent_peak() == 3
    assert sessions.take_recent_peak() == 0  # counted afresh for each log line
    sessions.get("http://a.example.com/x").close()
    assert sessions.take_recent_peak() == 1
    assert sessions.connections() == {"open": 1, "peak": 3}


def test_the_connections_open_before_a_failed_request_closes_them_are_counted():
    pool = CountingPool(HEADERS + b"5\r\nhello\r\n0\r\n\r\n")
    sessions = _sessions(pool)
    for host in HOSTS[:2]:
        sessions.get(f"http://{host}/x").close()
    sessions.take_recent_peak()
    pool.answer = b""
    with pytest.raises(OSError, match="OutOfRetries"):
        sessions.get("http://pinned.example.com/x")
    assert sessions.take_recent_peak() == 2
    assert sessions.connections() == {"open": 0, "peak": 2}
