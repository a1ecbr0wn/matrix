import importlib
import json
import sys
from types import SimpleNamespace

import pytest

from matrix_apps.core.config_store import ConfigWriteError
from matrix_apps.core.log import LogBuffer

READ_ONLY = (
    "the flash is read-only: the drive is set up for editing from a computer (usb_edit, or the button held at power-up)"
)
TOKEN = "a-long-enough-shared-secret"
NEW_TOKEN = "another-long-enough-secret"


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
    """Like the library's Response: the headers are what the constructor was given, and are not changed afterwards."""

    def __init__(self, request, body="", *, status=(200, "OK"), headers=None):
        self.request = request
        self.body = body
        self.status = status
        self.headers = dict(headers or {})

    def json(self):
        return json.loads(self.body)


class FakeJSONResponse(FakeResponse):
    def __init__(self, request, data, *, status=(200, "OK"), headers=None):
        super().__init__(request, json.dumps(data), status=status, headers=headers)


class FakeRequest:
    def __init__(self, token=None, query=None, body="", authorization=None):
        if authorization is not None:
            self.headers = {"Authorization": authorization}
        else:
            self.headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.query_params = dict(query or {})
        self.body = body


def _running():
    return {
        "hostname": "matrix-display",
        "local_clock": {"tz": "Europe/London", "label": "LDN"},
        "api_keys": {"tfl": "tfl-secret"},
        "control_api": {"token": TOKEN, "port": 5000},
        "app": [{"name": "london", "type": "weather", "location": "London,UK"}],
    }


@pytest.fixture
def module(mocker):
    fake = SimpleNamespace(Server=FakeServer, Request=FakeRequest, Response=FakeResponse, JSONResponse=FakeJSONResponse)
    mocker.patch.dict(sys.modules, {"adafruit_httpserver": fake})
    sys.modules.pop("matrix_apps.hardware.control_api", None)
    return importlib.import_module("matrix_apps.hardware.control_api")


class Harness:
    """A control API built on fakes, with what it saved, reloaded and logged recorded."""

    def __init__(
        self,
        module,
        config=None,
        token=TOKEN,
        config_state="ok",
        save_error=None,
        log_buffer=None,
        validate=None,
        update_state="idle",
        accept_updates=True,
        release="v0.1.3",
        has_claude_app=True,
    ):
        self.module = module
        self.release = release
        self.config = _running() if config is None else config
        self.saved = []
        self.reloads = 0
        self.reboots = 0
        self.update_requests = []
        self.update_state = update_state
        self.claude_usage = []
        self.logged = []
        self.state = {"config_state": config_state, "config_error": None if config_state == "ok" else "why"}

        def save(config, backup=True):
            if save_error:
                raise save_error
            self.saved.append((config, backup))

        def request_reload():
            self.reloads += 1

        def request_reboot():
            self.reboots += 1

        def request_update(action):
            self.update_requests.append(action)
            return accept_updates

        def show_claude_usage(five_hour, seven_day):
            self.claude_usage.append((five_hour, seven_day))
            return has_claude_app

        def status():
            return {
                "circuitpython": "10.3.1",
                "uptime_s": 42,
                "free_kb": 1690,
                "connections": {"open": 0, "peak": 4},
                "current_app": "london",
                "update": {
                    "state": self.update_state,
                    "version": "v0.1.3",
                    "latest": None,
                    "checked": None,
                    "result": None,
                    "ok": None,
                },
                **self.state,
            }

        self.server = module.build_control_api(
            self.config,
            token,
            object(),
            config_state=config_state,
            status=status,
            request_reload=request_reload,
            request_reboot=request_reboot,
            request_update=request_update,
            show_claude_usage=show_claude_usage,
            release=release,
            save=save,
            **({"validate": validate} if validate else {}),
            log_buffer=log_buffer or LogBuffer(),
            log_line=self.logged.append,
        )

    def call(self, method, path, token=TOKEN, **kwargs):
        handler = self.server.routes.get((path, method)) or self.server.routes[("/....", method)]
        return handler(FakeRequest(token=token, **kwargs))


@pytest.fixture
def harness(module):
    return Harness(module)


ROUTES = [
    ("GET", "/versions"),
    ("GET", "/v1/status"),
    ("GET", "/v1/config"),
    ("PUT", "/v1/config"),
    ("POST", "/v1/config/validate"),
    ("POST", "/v1/reload"),
    ("POST", "/v1/reboot"),
    ("POST", "/v1/update/check"),
    ("POST", "/v1/update/apply"),
    ("PUT", "/v1/claude-usage"),
    ("GET", "/v1/log"),
]


# --- authentication


@pytest.mark.parametrize(("method", "path"), ROUTES + [("GET", "/nothing-here"), ("DELETE", "/v1/config")])
@pytest.mark.parametrize("token", [None, "wrong", TOKEN[:-1], TOKEN + "x", TOKEN.upper()])
def test_a_request_without_the_right_token_is_refused_with_401_and_no_body(harness, method, path, token):
    response = harness.call(method, path, token=token, body="{}")
    assert response.status[0] == 401
    assert response.body == ""
    assert harness.saved == [] and harness.reloads == 0 and harness.reboots == 0


@pytest.mark.parametrize(
    "authorization",
    ["Bearer ", "Bearer", TOKEN, "Basic " + TOKEN, "bearer " + TOKEN, "Bearer  " + TOKEN, "Bearer " + TOKEN + " "],
)
def test_only_the_exact_bearer_form_is_accepted(harness, authorization):
    handler = harness.server.routes[("/v1/status", "GET")]
    assert handler(FakeRequest(authorization=authorization)).status[0] == 401


def test_the_token_in_the_url_is_not_accepted(harness):
    handler = harness.server.routes[("/v1/log", "GET")]
    assert handler(FakeRequest(query={"token": TOKEN})).status[0] == 401


def test_a_request_with_the_right_token_is_not_refused(harness):
    assert harness.call("GET", "/v1/status").status[0] == 200


@pytest.mark.parametrize("token", [None, "", "short", "x" * 15, 12345678901234567890, ["x" * 20]])
def test_an_unusable_token_stops_the_api_from_starting_and_the_reason_is_logged_without_the_token(module, token):
    harness = Harness(module, token=token)
    assert harness.server is None
    assert len(harness.logged) == 1
    assert harness.logged[0].startswith("control: API disabled")
    assert "16" in harness.logged[0]
    assert "short" not in harness.logged[0].replace("shorter", "")


def test_a_token_of_exactly_sixteen_characters_is_usable(module):
    assert Harness(module, token="x" * 16).server is not None


@pytest.mark.parametrize(
    ("given", "expected", "same"),
    [
        ("abc", "abc", True),
        ("abc", "abd", False),
        ("ab", "abc", False),
        ("abcd", "abc", False),
        ("", "abc", False),
        ("é", "é", True),
    ],
)
def test_the_token_comparison(module, given, expected, same):
    assert module._same(given, expected) is same


# --- versions


def test_versions_lists_what_the_board_serves(harness):
    assert harness.call("GET", "/versions").json() == {"versions": [1], "latest": 1}


@pytest.mark.parametrize("path", ["/status", "/config", "/log", "/v2/status", "/v0/config", "/v1", "/v1/nothing"])
def test_a_path_outside_the_served_version_is_404_with_the_served_versions_once_the_token_is_checked(harness, path):
    response = harness.call("GET", path)
    assert response.status[0] == 404
    assert response.json() == {"error": "not found", "versions": [1]}


def test_the_earlier_unversioned_interface_is_gone(harness):
    assert ("/config", "GET") not in harness.server.routes and ("/config", "POST") not in harness.server.routes
    assert harness.call("POST", "/config", body="{}").status[0] == 404


def test_a_known_path_with_the_wrong_method_is_404(harness):
    assert harness.call("POST", "/v1/status").status[0] == 404
    assert harness.call("DELETE", "/v1/config").status[0] == 404


def test_the_served_paths_are_versions_and_those_under_v1_with_a_catch_all_last(harness):
    paths = {path for path, _ in harness.server.routes}
    assert paths == {
        "/versions",
        "/v1/status",
        "/v1/config",
        "/v1/config/validate",
        "/v1/reload",
        "/v1/reboot",
        "/v1/update/check",
        "/v1/update/apply",
        "/v1/claude-usage",
        "/v1/log",
        "/....",
    }


# --- status


def test_status_carries_the_version_the_state_of_the_board_and_the_boot_id(module):
    buffer = LogBuffer()
    harness = Harness(module, log_buffer=buffer)
    assert harness.call("GET", "/v1/status").json() == {
        "api_version": 1,
        "circuitpython": "10.3.1",
        "uptime_s": 42,
        "free_kb": 1690,
        "connections": {"open": 0, "peak": 4},
        "current_app": "london",
        "update": {
            "state": "idle",
            "version": "v0.1.3",
            "latest": None,
            "checked": None,
            "result": None,
            "ok": None,
        },
        "config_state": "ok",
        "config_error": None,
        "boot": buffer.boot,
    }


def test_status_reports_a_fallback_and_why(module):
    body = Harness(module, config_state="fallback").call("GET", "/v1/status").json()
    assert (body["config_state"], body["config_error"]) == ("fallback", "why")


# --- reading the configuration


def test_get_config_masks_every_secret(harness):
    body = harness.call("GET", "/v1/config").json()
    assert body["api_keys"] == {"tfl": "<hidden>"} and body["control_api"] == {"token": "<hidden>", "port": 5000}
    assert body["app"] == _running()["app"]


def test_the_token_and_the_keys_are_nowhere_in_the_answer(harness):
    text = harness.call("GET", "/v1/config").body
    assert TOKEN not in text and "tfl-secret" not in text


def test_get_config_does_not_change_the_running_configuration(harness):
    harness.call("GET", "/v1/config")
    assert harness.config == _running()


# --- validating and replacing the configuration


def _masked_change(**changes):
    new = json.loads(json.dumps(_running()))
    new["api_keys"]["tfl"] = "<hidden>"
    new["control_api"]["token"] = "<hidden>"
    new.update(changes)
    return json.dumps(new)


def test_put_saves_a_valid_configuration_with_the_secrets_put_back_and_then_asks_for_a_reload(harness):
    response = harness.call("PUT", "/v1/config", body=_masked_change(hostname="board-two"))
    assert response.status[0] == 200
    assert response.json() == {"applied": True, "reloading": True}
    ((saved, backup),) = harness.saved
    assert saved == dict(_running(), hostname="board-two")
    assert backup is True
    assert harness.reloads == 1
    assert harness.logged == ["control: config applied"]


def test_put_takes_a_new_secret_when_one_is_sent(harness):
    new = json.loads(_masked_change())
    new["api_keys"]["tfl"] = "fresh-key"
    new["control_api"]["token"] = NEW_TOKEN
    assert harness.call("PUT", "/v1/config", body=json.dumps(new)).status[0] == 200
    assert harness.saved[0][0]["api_keys"] == {"tfl": "fresh-key"}
    assert harness.saved[0][0]["control_api"]["token"] == NEW_TOKEN


def test_put_accepts_the_body_as_bytes(harness):
    assert harness.call("PUT", "/v1/config", body=_masked_change().encode("utf-8")).status[0] == 200


def test_put_does_not_change_the_running_configuration_itself(harness):
    harness.call("PUT", "/v1/config", body=_masked_change(hostname="board-two"))
    assert harness.config == _running()


def test_an_invalid_configuration_gets_422_with_every_problem_and_nothing_is_written_or_reloaded(harness):
    bad = json.loads(_masked_change())
    bad["display"] = {"brightness": 7}
    bad["app"] = [{"type": "toaster"}]
    response = harness.call("PUT", "/v1/config", body=json.dumps(bad))
    assert response.status[0] == 422
    errors = response.json()["errors"]
    assert {error["path"] for error in errors} == {"display.brightness", "app[0]"}
    assert all(set(error) == {"path", "message"} for error in errors)
    assert harness.saved == [] and harness.reloads == 0
    assert harness.logged == ["control: config rejected, 2 errors"]


def test_one_error_is_logged_in_the_singular(harness):
    harness.call("PUT", "/v1/config", body=_masked_change(display={"brightness": 7}))
    assert harness.logged == ["control: config rejected, 1 error"]


def test_the_log_never_holds_the_body_or_a_secret(module):
    buffer = LogBuffer()
    harness = Harness(module, log_buffer=buffer)
    bad = json.loads(_masked_change())
    bad["api_keys"]["tfl"] = "leaky-new-key"
    bad["app"] = [{"type": "toaster"}]
    harness.call("PUT", "/v1/config", body=json.dumps(bad))
    assert all("leaky-new-key" not in line and TOKEN not in line for line in harness.logged)


def test_a_placeholder_with_no_running_value_is_a_422_that_names_the_path(module):
    harness = Harness(module, config={**_running(), "api_keys": {}})
    response = harness.call("PUT", "/v1/config", body=_masked_change())
    assert response.status[0] == 422
    assert {"path": "api_keys.tfl", "message": "has no value to keep"} in response.json()["errors"]
    assert harness.saved == []


@pytest.mark.parametrize("body", ["", "   ", "{not json", "[1", b"\xff\xfe\x00", b""])
def test_a_body_that_is_not_json_is_a_400_and_nothing_is_written(harness, body):
    response = harness.call("PUT", "/v1/config", body=body)
    assert response.status[0] == 400
    assert response.json() == {"error": "the body must be JSON"}
    assert harness.saved == [] and harness.reloads == 0


@pytest.mark.parametrize("body", ["[]", "5", '"text"', "null"])
def test_json_that_is_not_an_object_is_a_422_at_the_root(harness, body):
    response = harness.call("PUT", "/v1/config", body=body)
    assert response.status[0] == 422
    assert response.json()["errors"] == [{"path": "", "message": "the configuration must be an object"}]


def test_a_body_over_the_size_limit_is_413_and_is_not_parsed(harness):
    response = harness.call("PUT", "/v1/config", body="x" * (harness.module.MAX_BODY_BYTES + 1))
    assert response.status[0] == 413
    assert harness.saved == []


@pytest.mark.parametrize("control_api", [{}, {"token": "short"}, {"token": 5}, {"port": 5000}])
def test_a_configuration_that_would_leave_the_api_without_a_usable_token_is_refused(harness, control_api):
    response = harness.call("PUT", "/v1/config", body=_masked_change(control_api=control_api))
    assert response.status[0] == 422
    assert [error["path"] for error in response.json()["errors"]] == ["control_api.token"]
    assert harness.saved == []


def test_a_configuration_without_a_control_api_section_is_refused_for_the_same_reason(harness):
    new = json.loads(_masked_change())
    del new["control_api"]
    response = harness.call("PUT", "/v1/config", body=json.dumps(new))
    assert [error["path"] for error in response.json()["errors"]] == ["control_api.token"]


def test_a_flash_that_a_computer_has_mounted_is_a_409_with_the_reason_and_no_reload(module):
    harness = Harness(module, save_error=ConfigWriteError(READ_ONLY))
    response = harness.call("PUT", "/v1/config", body=_masked_change())
    assert response.status[0] == 409
    assert response.json() == {"error": READ_ONLY}
    assert harness.reloads == 0
    assert harness.logged == [f"control: config not saved, {READ_ONLY}"]


def test_when_the_board_runs_a_fallback_the_broken_file_does_not_replace_the_backup(module):
    harness = Harness(module, config_state="fallback")
    assert harness.call("PUT", "/v1/config", body=_masked_change()).status[0] == 200
    assert harness.saved[0][1] is False


def test_a_save_does_not_work_out_the_status_which_can_run_the_board_out_of_stack(module, mocker):
    status = mocker.Mock(side_effect=RuntimeError("pystack exhausted"))
    save = mocker.Mock()
    request_reload = mocker.Mock()
    server = module.build_control_api(
        _running(),
        TOKEN,
        object(),
        config_state="ok",
        status=status,
        request_reload=request_reload,
        request_reboot=mocker.Mock(),
        save=save,
        log_line=mocker.Mock(),
    )
    response = server.routes[("/v1/config", "PUT")](FakeRequest(token=TOKEN, body=_masked_change()))
    assert response.status[0] == 200
    save.assert_called_once_with(mocker.ANY, backup=True)
    request_reload.assert_called_once_with()
    status.assert_not_called()


def test_validate_checks_without_writing_or_reloading(harness):
    ok = harness.call("POST", "/v1/config/validate", body=_masked_change())
    assert ok.status[0] == 200 and ok.json() == {"valid": True}
    bad = harness.call("POST", "/v1/config/validate", body=_masked_change(display={"brightness": 7}))
    assert bad.status[0] == 422 and bad.json()["errors"][0]["path"] == "display.brightness"
    assert harness.saved == [] and harness.reloads == 0
    assert harness.logged == []


def test_validate_has_the_same_body_rules_as_put(harness):
    assert harness.call("POST", "/v1/config/validate", body="{nope").status[0] == 400


# --- reload


def test_reload_is_202_and_asks_for_one_reload(harness):
    response = harness.call("POST", "/v1/reload")
    assert response.status[0] == 202
    assert response.json() == {"reloading": True}
    assert harness.reloads == 1
    assert harness.logged == ["control: reload requested"]


# --- update


@pytest.mark.parametrize("action", ["check", "apply"])
def test_an_update_request_is_202_and_asks_for_that_action(harness, action):
    response = harness.call("POST", f"/v1/update/{action}")
    assert response.status[0] == 202
    assert response.json() == {"requested": action}
    assert harness.update_requests == [action]
    assert harness.logged == [f"control: update {action} requested"]


@pytest.mark.parametrize(
    ("state", "reason"),
    [
        ("disabled", "updating is switched off"),
        ("usb", "the flash belongs to a computer over USB"),
        ("pending", "an installed release is waiting to confirm itself"),
    ],
)
def test_an_update_request_the_board_refuses_is_409_with_the_reason(module, state, reason):
    harness = Harness(module, update_state=state, accept_updates=False)
    response = harness.call("POST", "/v1/update/apply")
    assert response.status[0] == 409
    assert response.json() == {"error": reason}


def test_a_refusal_for_no_known_state_still_gets_a_reason(module):
    harness = Harness(module, update_state="idle", accept_updates=False)
    response = harness.call("POST", "/v1/update/check")
    assert response.status[0] == 409
    assert response.json() == {"error": "the board did not accept the request"}


def test_a_refusal_when_the_status_has_no_update_block_still_gets_a_reason(module):
    harness = Harness(module, accept_updates=False)
    original = harness.server.routes
    harness.state["update"] = None  # a status whose update is null, as a bug elsewhere might make it
    response = harness.call("POST", "/v1/update/check")
    assert original is harness.server.routes
    assert response.status[0] == 409


def test_the_update_paths_take_only_post(harness):
    assert harness.call("GET", "/v1/update/check").status[0] == 404
    assert harness.call("GET", "/v1/update/apply").status[0] == 404


def test_status_carries_the_update_state(harness):
    assert harness.call("GET", "/v1/status").json()["update"]["version"] == "v0.1.3"


# --- the log (see tests/test_log_buffer.py for the buffer itself)


def _buffer(count):
    buffer = LogBuffer()
    for n in range(count):
        buffer.append(n, f"line {n}")
    return buffer


def test_the_log_is_served_at_v1_log_for_get_only(module):
    server = Harness(module).server
    assert [key for key in server.routes if key[0] == "/v1/log"] == [("/v1/log", "GET")]


def test_the_answer_carries_boot_next_dropped_and_the_lines(module):
    buffer = _buffer(2)
    answer = Harness(module, log_buffer=buffer).call("GET", "/v1/log").json()
    assert answer == {
        "boot": buffer.boot,
        "next": 2,
        "dropped": 0,
        "lines": [{"seq": 0, "t": 0, "text": "line 0"}, {"seq": 1, "t": 1, "text": "line 1"}],
    }


def test_since_and_limit_come_from_the_query_string(module):
    answer = Harness(module, log_buffer=_buffer(10)).call("GET", "/v1/log", query={"since": "4", "limit": "2"}).json()
    assert [line["seq"] for line in answer["lines"]] == [4, 5]
    assert answer["next"] == 6


def test_without_since_the_most_recent_lines_are_returned(module):
    answer = Harness(module, log_buffer=_buffer(10)).call("GET", "/v1/log", query={"limit": "3"}).json()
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
def test_a_bad_since_or_limit_is_a_400_that_names_the_parameter(module, query):
    response = Harness(module, log_buffer=_buffer(3)).call("GET", "/v1/log", query=query)
    assert response.status[0] == 400
    assert next(iter(query)) in response.json()["error"]
    assert "lines" not in response.json()


def test_a_limit_above_the_buffer_size_is_cut_to_it(module):
    answer = Harness(module, log_buffer=_buffer(5)).call("GET", "/v1/log", query={"limit": "100000"}).json()
    assert len(answer["lines"]) == 5


def test_the_token_is_not_in_the_log_answer(module):
    assert TOKEN not in Harness(module, log_buffer=_buffer(3)).call("GET", "/v1/log").body


def test_the_default_buffer_is_the_one_log_writes_to(module):
    from matrix_apps.core import log

    log.log("written through log()")
    server = module.build_control_api(
        _running(),
        TOKEN,
        object(),
        config_state="ok",
        status=dict,
        request_reload=lambda: None,
        request_reboot=lambda: None,
        log_line=lambda line: None,
    )
    answer = server.routes[("/v1/log", "GET")](FakeRequest(token=TOKEN, query={"limit": "1"})).json()
    assert answer["lines"][-1]["text"] == "written through log()"


def test_a_ten_character_number_is_accepted_and_an_eleven_character_one_is_refused(module):
    harness = Harness(module, log_buffer=_buffer(3))
    accepted = harness.call("GET", "/v1/log", query={"since": "9" * 10})
    assert accepted.status[0] == 200 and accepted.json()["lines"] == []
    refused = harness.call("GET", "/v1/log", query={"since": "9" * 11})
    assert refused.status[0] == 400
    assert refused.json()["error"] == "since must be a whole number of at most 10 characters"


def test_an_overflow_while_reading_a_number_is_a_400_not_a_crash(module, mocker):
    # CPython's int() never overflows on a string; a build without big integers can.
    mocker.patch.object(module, "int", side_effect=OverflowError, create=True)
    response = Harness(module, log_buffer=_buffer(3)).call("GET", "/v1/log", query={"since": "5"})
    assert response.status[0] == 400
    assert response.json()["error"] == "since must be a whole number"


# --- failures that must not stop the board


TOKEN_IN_RAW_REQUEST = f"GET /x HTTP/1.1\r\nAuthorization:Bearer {TOKEN}\r\n\r\n"


@pytest.mark.parametrize(
    "error",
    [
        ValueError("Unparseable raw_request: ", TOKEN_IN_RAW_REQUEST.encode()),
        OSError(32, "Broken pipe"),
        RuntimeError(),
        MemoryError(),
    ],
)
def test_a_request_that_makes_the_server_raise_is_logged_by_error_type_only_and_the_board_carries_on(module, error):
    lines = []

    class Server:
        def poll(self):
            raise error

    module.poll_safely(Server(), log_line=lines.append)
    assert lines == [f"control: request failed ({type(error).__name__})"]
    assert all(TOKEN not in line for line in lines)


def test_a_poll_that_works_logs_nothing(module):
    lines, polled = [], []

    class Server:
        def poll(self):
            polled.append(True)

    module.poll_safely(Server(), log_line=lines.append)
    assert polled == [True] and lines == []


def test_an_error_that_is_not_a_network_or_request_failure_is_not_hidden(module):
    class Server:
        def poll(self):
            raise KeyError("a bug")

    with pytest.raises(KeyError):
        module.poll_safely(Server(), log_line=lambda line: None)


def test_start_api_starts_the_server_on_the_host_and_port_and_logs_it(module):
    lines, started = [], []

    class Server:
        def start(self, host, port):
            started.append((host, port))

    assert module.start_api(Server(), "192.168.1.50", 5000, log_line=lines.append) is True
    assert started == [("192.168.1.50", 5000)]
    assert lines == ["control: API on port 5000"]


def test_a_port_that_cannot_be_used_leaves_the_board_running_without_the_api(module):
    lines = []

    class Server:
        def start(self, host, port):
            raise OSError(98, "Address in use")

    assert module.start_api(Server(), "192.168.1.50", 80, log_line=lines.append) is False
    assert lines == ["control: API not started (OSError)"]


def test_the_server_gives_up_on_a_silent_client_quickly(harness):
    assert harness.server.socket_timeout == harness.module.SOCKET_TIMEOUT_S <= 0.5


@pytest.mark.parametrize("error", [RuntimeError(), MemoryError()])
def test_a_body_too_complex_to_read_is_a_400_and_not_a_crash(harness, mocker, error):
    mocker.patch.object(harness.module.json, "loads", side_effect=error)
    response = harness.call("PUT", "/v1/config", body="{}")
    assert response.status[0] == 400 and response.body == '{"error": "the body must be JSON"}'
    assert harness.saved == []


@pytest.mark.parametrize("error", [RuntimeError(), MemoryError()])
def test_a_configuration_too_complex_to_check_is_a_400_and_not_a_crash(module, error):
    def validate(config):
        raise error

    harness = Harness(module, validate=validate)
    response = harness.call("PUT", "/v1/config", body=_masked_change())
    assert response.status[0] == 400 and response.json() == {"error": "the configuration is too complex to check"}
    assert harness.saved == [] and harness.reloads == 0
    assert f"control: config check failed ({type(error).__name__})" in harness.logged


def test_the_catch_all_is_registered_after_every_other_route(harness):
    paths = [path for path, _ in harness.server.routes]
    first_catch_all = paths.index("/....")
    assert all(path == "/...." for path in paths[first_catch_all:])


def test_a_secret_put_back_into_the_candidate_is_never_in_a_422_answer_or_the_log(module):
    secret = "tfl-key-secret-77"
    running = _running()
    running["api_keys"]["tfl"] = secret
    harness = Harness(module, config=running)
    new = json.loads(_masked_change())
    new["app"] = [{"name": "bad", "type": "weather", "location": "x" * 300}, {"name": "bad", "type": "weather"}]
    response = harness.call("PUT", "/v1/config", body=json.dumps(new))
    assert response.status[0] == 422
    assert secret not in response.body and all(secret not in line for line in harness.logged)


@pytest.mark.parametrize(
    "error", [RuntimeError("Cannot start server on 192.168.1.5:80"), MemoryError(), OSError(98, "in use")]
)
def test_any_failure_to_start_leaves_the_board_running_without_the_api(module, error):
    lines = []

    class Server:
        def start(self, host, port):
            raise error

    assert module.start_api(Server(), "192.168.1.50", 80, log_line=lines.append) is False
    assert lines == [f"control: API not started ({type(error).__name__})"]


@pytest.mark.parametrize(
    "error", [RuntimeError("secret"), KeyError("secret"), TypeError("secret"), AttributeError("secret"), MemoryError()]
)
def test_an_exception_inside_a_handler_is_a_500_with_a_fixed_message_and_only_its_type_is_logged(module, error):
    harness = Harness(module, save_error=error)
    response = harness.call("PUT", "/v1/config", body=_masked_change())
    assert response.status[0] == 500
    assert response.body == '{"error": "the request failed"}'
    assert harness.logged == [f"control: handler failed on /v1/config ({type(error).__name__})"]
    assert harness.reloads == 0


@pytest.mark.parametrize("message", ["pystack exhausted", "maximum recursion depth exceeded"])
def test_running_out_of_stack_inside_a_handler_is_logged_with_its_message(module, message):
    harness = Harness(module, save_error=RuntimeError(message))
    assert harness.call("PUT", "/v1/config", body=_masked_change()).status[0] == 500
    assert harness.logged == [f"control: handler failed on /v1/config (RuntimeError: {message})"]


def test_an_error_that_can_hold_the_request_is_never_turned_into_text(module):
    class RequestError(ValueError):
        def __str__(self):
            raise MemoryError

    lines = []
    module.poll_safely(_server_raising(RequestError()), log_line=lines.append, clock=lambda: 100.0)
    assert lines == ["control: request failed (RequestError)"]


def test_a_failure_logged_over_and_over_is_logged_once_per_interval_with_a_count_of_the_rest(module):
    lines, now = [], [100.0]

    class Server:
        def poll(self):
            raise ValueError(TOKEN_IN_RAW_REQUEST)

    for moment in (100.0, 100.5, 101.0, 109.0, 111.0, 111.5):
        now[0] = moment
        module.poll_safely(Server(), log_line=lines.append, clock=lambda: now[0])
    assert lines == ["control: request failed (ValueError)", "control: request failed (ValueError, 3 more)"]


def test_a_different_kind_of_failure_is_logged_at_once(module):
    lines = []

    def server_raising(error):
        class Server:
            def poll(self):
                raise error

        return Server()

    module.poll_safely(server_raising(ValueError()), log_line=lines.append, clock=lambda: 100.0)
    module.poll_safely(server_raising(OSError()), log_line=lines.append, clock=lambda: 100.1)
    assert lines == ["control: request failed (ValueError)", "control: request failed (OSError)"]


def _server_raising(error):
    class Server:
        def poll(self):
            raise error

    return Server()


def test_failures_that_alternate_between_types_are_each_limited_and_their_counts_are_kept(module):
    lines, now = [], [0.0]
    for moment, error in [
        (0.0, ValueError()),
        (0.1, OSError()),
        (0.2, ValueError()),
        (0.3, OSError()),
        (0.4, ValueError()),
        (10.5, ValueError()),
        (10.6, OSError()),
    ]:
        now[0] = moment
        module.poll_safely(_server_raising(error), log_line=lines.append, clock=lambda: now[0])
    assert lines == [
        "control: request failed (ValueError)",
        "control: request failed (OSError)",
        "control: request failed (ValueError, 2 more)",
        "control: request failed (OSError, 1 more)",
    ]


def test_a_failure_is_logged_again_exactly_when_the_interval_has_passed(module):
    lines = []
    for moment in (0.0, 9.99, 10.0):
        module.poll_safely(_server_raising(ValueError()), log_line=lines.append, clock=lambda moment=moment: moment)
    assert lines == ["control: request failed (ValueError)", "control: request failed (ValueError, 1 more)"]


def test_a_flood_of_bad_requests_does_not_hide_a_failure_inside_a_handler(module):
    harness = Harness(module, save_error=ValueError("x"))
    module.poll_safely(_server_raising(ValueError()), log_line=harness.logged.append, clock=lambda: 1.0)
    harness.call("PUT", "/v1/config", body=_masked_change())
    assert harness.logged == [
        "control: request failed (ValueError)",
        "control: handler failed on /v1/config (ValueError)",
    ]


def test_a_handler_failure_with_an_os_error_is_a_500_too(module):
    harness = Harness(module, save_error=OSError(5, "io"))
    response = harness.call("PUT", "/v1/config", body=_masked_change())
    assert response.status[0] == 500 and response.body == '{"error": "the request failed"}'


def test_a_refused_request_never_reaches_a_handler_or_the_failure_log(module):
    harness = Harness(module, save_error=RuntimeError())
    assert harness.call("PUT", "/v1/config", token="wrong", body=_masked_change()).status[0] == 401
    assert harness.logged == []


def test_the_reload_is_requested_before_the_outcome_is_logged_so_a_failing_log_cannot_lose_it(module):
    harness = Harness(module)
    reloads_when_logged = []

    def failing_log(line):
        if line == "control: config applied":
            reloads_when_logged.append(harness.reloads)
            raise MemoryError

    harness.server = module.build_control_api(
        harness.config,
        TOKEN,
        object(),
        config_state="ok",
        status=dict,
        request_reload=lambda: setattr(harness, "reloads", harness.reloads + 1),
        request_reboot=lambda: None,
        save=lambda config, backup=True: None,
        log_line=failing_log,
    )
    harness.call("PUT", "/v1/config", body=_masked_change())
    assert harness.reloads == 1
    assert reloads_when_logged[0] == 1


# --- reboot


def test_a_reboot_request_is_answered_202_and_asks_for_one_reboot(harness):
    response = harness.call("POST", "/v1/reboot")
    assert response.status[0] == 202
    assert response.json() == {"rebooting": True}
    assert harness.reboots == 1 and harness.reloads == 0
    assert harness.logged == ["control: reboot requested"]


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_every_authenticated_answer_carries_the_release(harness, method, path):
    response = harness.call(method, path)
    assert response.headers == {"X-Matrix-Release": "v0.1.3"}


def test_a_refusal_carries_the_release_too(module):
    harness = Harness(module, update_state="disabled", accept_updates=False)
    response = harness.call("POST", "/v1/update/apply")
    assert response.status[0] == 409
    assert response.headers == {"X-Matrix-Release": "v0.1.3"}


def test_an_unauthorized_answer_does_not_carry_the_release(harness):
    response = harness.call("GET", "/v1/status", token="wrong-token-wrong-token")
    assert response.status[0] == 401
    assert response.headers == {}


def test_a_board_with_no_release_sends_no_header(module):
    harness = Harness(module, release=None)
    assert harness.call("GET", "/v1/status").headers == {}


@pytest.mark.parametrize("tag", ["latest", "v1.2", "v1.2.3\r\nX-Evil: 1", "", "v1.2.x"])
def test_text_that_is_not_a_release_tag_is_never_sent(module, tag):
    harness = Harness(module, release=tag)
    assert harness.call("GET", "/v1/status").headers == {}


def test_a_failed_handler_still_carries_the_release(module):
    def broken():
        raise OSError("flash")

    api = module.build_control_api(
        _running(),
        TOKEN,
        object(),
        config_state="ok",
        status=broken,
        request_reload=lambda: None,
        request_reboot=lambda: None,
        release="v0.1.3",
        log_line=lambda line: None,
    )
    response = api.routes[("/v1/status", "GET")](FakeRequest(token=TOKEN))
    assert response.status[0] == 500
    assert response.headers == {"X-Matrix-Release": "v0.1.3"}


RELEASE_HEADERS = {"X-Matrix-Release": "v0.1.3"}


def test_the_release_is_on_the_answers_the_helpers_build(module):
    """The 413, 400, 422 and "too complex" answers are built outside the route handlers, from the same headers."""

    def too_complex(config):
        raise RuntimeError

    harness = Harness(module)
    oversized = harness.call("PUT", "/v1/config", body="x" * (module.MAX_BODY_BYTES + 1))
    not_json = harness.call("PUT", "/v1/config", body="not json")
    invalid = json.loads(_masked_change())
    invalid["display"] = {"brightness": 7}
    refused = harness.call("PUT", "/v1/config", body=json.dumps(invalid))
    complex_ = Harness(module, validate=too_complex).call("PUT", "/v1/config", body=_masked_change())
    assert [r.status[0] for r in (oversized, not_json, refused, complex_)] == [413, 400, 422, 400]
    for response in (oversized, not_json, refused, complex_):
        assert response.headers == RELEASE_HEADERS


def test_one_answers_headers_are_not_shared_with_the_next(harness):
    first = harness.call("GET", "/v1/status")
    first.headers["X-Other"] = "changed"
    assert harness.call("GET", "/v1/status").headers == RELEASE_HEADERS


def test_reboot_takes_only_post(harness):
    assert ("/v1/reboot", "GET") not in harness.server.routes


def test_a_reboot_is_refused_while_an_installed_release_waits_to_confirm_itself(module):
    harness = Harness(module, update_state="pending")
    response = harness.call("POST", "/v1/reboot")
    assert response.status[0] == 409
    assert response.json() == {"error": "an installed release is waiting to confirm itself"}
    assert harness.reboots == 0


# --- Claude usage


def _put_usage(harness, body):
    return harness.call("PUT", "/v1/claude-usage", body=body)


@pytest.mark.parametrize(
    ("body", "usage"),
    [
        ('{"five_hour": 23, "seven_day": 41}', (23, 41)),
        ('{"five_hour": 0, "seven_day": 100}', (0, 100)),
        ('{"five_hour": 12.5, "seven_day": 41.4}', (13, 41)),
        ('{"seven_day": 41}', (None, 41)),
        ('{"five_hour": 23, "seven_day": null}', (23, None)),
        ('{"five_hour": 1e300, "seven_day": 1%s}' % ("0" * 400), (999, 999)),
    ],
)
def test_claude_usage_is_given_to_the_apps_as_whole_percentages(harness, body, usage):
    response = _put_usage(harness, body)
    assert response.status[0] == 200 and response.json() == {"shown": True}
    assert harness.claude_usage == [usage]
    assert harness.saved == [] and harness.reloads == 0 and harness.logged == []


def test_claude_usage_with_no_app_to_show_it_is_harmless(module):
    response = _put_usage(Harness(module, has_claude_app=False), '{"five_hour": 23}')
    assert response.status[0] == 200 and response.json() == {"shown": False}


@pytest.mark.parametrize("value", ["-1", '"23"', "true", "[23]", "{}", "NaN", "Infinity", "-Infinity"])
def test_a_bad_claude_usage_value_is_a_422_that_names_it_and_nothing_changes(harness, value):
    response = _put_usage(harness, '{"five_hour": %s, "seven_day": 41}' % value)
    assert response.status[0] == 422
    assert [error["path"] for error in response.json()["errors"]] == ["five_hour"]
    assert harness.claude_usage == []


def test_a_claude_usage_body_that_is_not_an_object_or_not_json_changes_nothing(harness):
    assert _put_usage(harness, "[23, 41]").status[0] == 422
    assert _put_usage(harness, "23%").status[0] == 400
    assert harness.claude_usage == []
