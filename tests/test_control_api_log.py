import importlib
import json
import sys
from types import SimpleNamespace

import pytest

from matrix_apps.core.log import LogBuffer

TOKEN = "a-long-enough-shared-secret"


class FakeServer:
    """Stands in for adafruit_httpserver.Server: records the handler registered for each path and method."""

    def __init__(self, socket_pool, debug=False):
        self.routes = {}

    def route(self, path, methods):
        def register(handler):
            for method in methods:
                self.routes[(path, method)] = handler
            return handler

        return register


class FakeResponse:
    def __init__(self, request, body="", *, status=(200, "OK")):
        self.request = request
        self.body = body
        self.status = status

    def json(self):
        return json.loads(self.body)


class FakeJSONResponse(FakeResponse):
    def __init__(self, request, data, *, status=(200, "OK")):
        super().__init__(request, json.dumps(data), status=status)


class FakeRequest:
    def __init__(self, token=None, query=None):
        self.headers = {"Authorization": "Bearer %s" % token} if token else {}
        self.query_params = dict(query or {})
        self.body = ""


@pytest.fixture
def control_api(mocker):
    fake = SimpleNamespace(
        Server=FakeServer, Request=FakeRequest, Response=FakeResponse, JSONResponse=FakeJSONResponse
    )
    mocker.patch.dict(sys.modules, {"adafruit_httpserver": fake})
    sys.modules.pop("matrix_apps.hardware.control_api", None)
    module = importlib.import_module("matrix_apps.hardware.control_api")
    mocker.patch.object(module, "load_overrides", return_value={})
    return module


def _log_route(control_api, buffer):
    server = control_api.build_control_api({}, TOKEN, lambda config: None, object(), log_buffer=buffer)
    return server.routes[("/v1/log", "GET")]


def _buffer(count):
    buffer = LogBuffer()
    for n in range(count):
        buffer.append(n, "line %d" % n)
    return buffer


def test_the_log_is_served_at_v1_log_for_get_only(control_api):
    server = control_api.build_control_api({}, TOKEN, lambda config: None, object(), log_buffer=LogBuffer())
    assert ("/v1/log", "GET") in server.routes
    assert [key for key in server.routes if key[0] == "/v1/log"] == [("/v1/log", "GET")]


def test_a_request_without_the_token_gets_no_lines(control_api):
    handler = _log_route(control_api, _buffer(3))
    response = handler(FakeRequest())
    assert response.status[0] >= 400
    assert "line 0" not in response.body


def test_a_request_with_a_wrong_token_gets_no_lines(control_api):
    handler = _log_route(control_api, _buffer(3))
    response = handler(FakeRequest(token="wrong"))
    assert response.status[0] >= 400
    assert "line 0" not in response.body


def test_the_answer_carries_boot_next_dropped_and_the_lines(control_api):
    buffer = _buffer(2)
    answer = _log_route(control_api, buffer)(FakeRequest(token=TOKEN)).json()
    assert answer == {
        "boot": buffer.boot,
        "next": 2,
        "dropped": 0,
        "lines": [{"seq": 0, "t": 0, "text": "line 0"}, {"seq": 1, "t": 1, "text": "line 1"}],
    }


def test_since_and_limit_come_from_the_query_string(control_api):
    handler = _log_route(control_api, _buffer(10))
    answer = handler(FakeRequest(token=TOKEN, query={"since": "4", "limit": "2"})).json()
    assert [line["seq"] for line in answer["lines"]] == [4, 5]
    assert answer["next"] == 6


def test_without_since_the_most_recent_lines_are_returned(control_api):
    handler = _log_route(control_api, _buffer(10))
    answer = handler(FakeRequest(token=TOKEN, query={"limit": "3"})).json()
    assert [line["seq"] for line in answer["lines"]] == [7, 8, 9]


@pytest.mark.parametrize(
    "query",
    [
        {"since": "abc"},
        {"since": ""},
        {"since": "-1"},
        {"since": "1.5"},
        {"since": "9" * 40},
        {"limit": "x"},
        {"limit": ""},
        {"limit": "0"},
        {"limit": "-3"},
        {"limit": "9" * 40},
    ],
)
def test_a_bad_since_or_limit_is_a_400_that_names_the_parameter(control_api, query):
    handler = _log_route(control_api, _buffer(3))
    response = handler(FakeRequest(token=TOKEN, query=query))
    assert response.status[0] == 400
    assert next(iter(query)) in response.json()["error"]
    assert "lines" not in response.json()


def test_a_limit_above_the_buffer_size_is_cut_to_it(control_api):
    handler = _log_route(control_api, _buffer(5))
    answer = handler(FakeRequest(token=TOKEN, query={"limit": "100000"})).json()
    assert len(answer["lines"]) == 5


def test_the_token_is_not_in_the_answer(control_api):
    answer = _log_route(control_api, _buffer(3))(FakeRequest(token=TOKEN))
    assert TOKEN not in answer.body


def test_the_default_buffer_is_the_one_log_writes_to(control_api):
    from matrix_apps.core import log

    log.log("written through log()")
    server = control_api.build_control_api({}, TOKEN, lambda config: None, object())
    answer = server.routes[("/v1/log", "GET")](FakeRequest(token=TOKEN, query={"limit": "1"})).json()
    assert answer["lines"][-1]["text"] == "written through log()"


def test_a_ten_character_number_is_accepted_and_an_eleven_character_one_is_refused(control_api):
    handler = _log_route(control_api, _buffer(3))
    accepted = handler(FakeRequest(token=TOKEN, query={"since": "9" * 10}))
    assert accepted.status[0] == 200 and accepted.json()["lines"] == []
    refused = handler(FakeRequest(token=TOKEN, query={"since": "9" * 11}))
    assert refused.status[0] == 400
    assert refused.json()["error"] == "since must be a whole number of at most 10 characters"


def test_an_overflow_while_reading_a_number_is_a_400_not_a_crash(control_api, mocker):
    # CPython's int() never overflows on a string; a build without big integers can.
    mocker.patch.object(control_api, "int", side_effect=OverflowError, create=True)
    response = _log_route(control_api, _buffer(3))(FakeRequest(token=TOKEN, query={"since": "5"}))
    assert response.status[0] == 400
    assert response.json()["error"] == "since must be a whole number"
