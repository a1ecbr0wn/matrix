"""Tests of the change made to adafruit_requests, run against the real library with a socket that answers from memory."""

import adafruit_requests
import pytest

from matrix_apps.core.http import throw_away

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
