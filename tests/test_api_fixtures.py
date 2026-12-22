"""The control API's answers against the shared JSON fixtures that the Rust tool's tests also use.

Volatile fields (uptime, free memory, the boot identifier) are compared by type only.
"""

# ruff: noqa: F811  (the imported `module` fixture is named again as a test argument)
import json
from pathlib import Path

from test_control_api import TOKEN, Harness, module  # noqa: F401

from matrix_apps.core.config_store import ConfigWriteError
from matrix_apps.core.log import LogBuffer

FIXTURES = Path(__file__).parent / "fixtures" / "api_v1"
VOLATILE = {"uptime_s", "free_kb", "boot"}


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text())


def assert_matches(actual, expected, volatile=VOLATILE):
    """Equal, except that a volatile key only needs the same type; nested lists compare item by item."""
    if isinstance(expected, dict):
        assert isinstance(actual, dict) and actual.keys() == expected.keys()
        for key, value in expected.items():
            if key in volatile:
                assert type(actual[key]) is type(value), key
            else:
                assert_matches(actual[key], value, volatile)
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected)
        for got, want in zip(actual, expected):
            assert_matches(got, want, volatile)
    else:
        assert actual == expected


def test_versions(module):
    assert Harness(module).call("GET", "/versions").json() == fixture("versions")


def test_status(module):
    assert_matches(Harness(module).call("GET", "/v1/status").json(), fixture("status"))


def test_config_is_masked(module):
    assert Harness(module).call("GET", "/v1/config").json() == fixture("config_masked")


def test_validate_ok(module):
    harness = Harness(module)
    response = harness.call("POST", "/v1/config/validate", body=json.dumps(fixture("config_masked")))
    assert response.status[0] == 200 and response.json() == fixture("validate_ok")


def test_validate_422(module):
    harness = Harness(module, validate=lambda config: [("app.london.type", "unknown app type")])
    response = harness.call("POST", "/v1/config/validate", body=json.dumps(fixture("config_masked")))
    assert response.status[0] == 422 and response.json() == fixture("validate_422")


def test_put_ok(module):
    response = Harness(module).call("PUT", "/v1/config", body=json.dumps(fixture("config_masked")))
    assert response.status[0] == 200 and response.json() == fixture("put_ok")


def test_put_409(module):
    error = ConfigWriteError(
        "the flash is read-only: the drive is set up for editing from a computer "
        "(usb_edit, or the button held at power-up)"
    )
    response = Harness(module, save_error=error).call("PUT", "/v1/config", body=json.dumps(fixture("config_masked")))
    assert response.status[0] == 409 and response.json() == fixture("put_409")


def test_claude_usage(module):
    response = Harness(module).call("PUT", "/v1/claude-usage", body='{"five_hour": 23, "seven_day": 41}')
    assert response.status[0] == 200 and response.json() == fixture("claude_usage_ok")


def test_reboot(module):
    response = Harness(module).call("POST", "/v1/reboot")
    assert response.status[0] == 202 and response.json() == fixture("reboot")


def test_reload(module):
    response = Harness(module).call("POST", "/v1/reload")
    assert response.status[0] == 202 and response.json() == fixture("reload")


def test_update_requested(module):
    response = Harness(module).call("POST", "/v1/update/check")
    assert response.status[0] == 202 and response.json() == fixture("update_requested")


def test_update_refused_409(module):
    harness = Harness(module, update_state="disabled", accept_updates=False)
    response = harness.call("POST", "/v1/update/check")
    assert response.status[0] == 409 and response.json() == fixture("update_refused_409")


def test_not_found(module):
    response = Harness(module).call("GET", "/v2/status")
    assert response.status[0] == 404 and response.json() == fixture("not_found_404")


def test_log(module):
    buffer = LogBuffer()
    buffer.append(0, "boot")
    buffer.append(1, "wifi up")
    response = Harness(module, log_buffer=buffer).call("GET", "/v1/log")
    assert_matches(response.json(), fixture("log"))
    assert response.json()["lines"][1]["text"] == "wifi up"


def test_an_unauthorized_request_has_no_body(module):
    response = Harness(module).call("GET", "/v1/status", token="x" * len(TOKEN))
    assert response.status[0] == 401 and response.body == ""
