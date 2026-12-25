import json
import time

from adafruit_httpserver import JSONResponse, Request, Response, Server

from ..core.claude_bars import check_usage
from ..core.config_secrets import mask_config, restore_hidden
from ..core.config_store import ConfigWriteError, save_config
from ..core.config_validation import MIN_TOKEN_CHARS, validate_config
from ..core.log import BUFFER, log
from ..core.updater import parse_version

# The API versions this board serves, oldest first. Every path but /versions sits under /v<version>.
API_VERSIONS = [1]
_LATEST = API_VERSIONS[-1]
# The most bytes a request body may hold; a configuration is a few KB.
MAX_BODY_BYTES = 32768
# The most characters a numeric query parameter such as `since` may have.
_MAX_PARAM_CHARS = 10
# How long the server waits on a client that has connected and sent nothing. The main loop is stopped meanwhile, so it
# is short; a configuration is a few KB and arrives well within it.
SOCKET_TIMEOUT_S = 0.5
# A failure of the same kind is logged at most this often, with a count of those skipped, so that a flood of bad
# requests cannot push every other line out of the 100-line log.
FAILURE_LOG_INTERVAL_S = 10
# The interpreter's own messages for running out of stack, which are logged beside the error's type. No other message
# is, as it could quote the request or the configuration.
_STACK_MESSAGES = ("pystack exhausted", "maximum recursion depth exceeded")
_BEARER = "Bearer "
# The header that tells a client which release the board runs, so that an older client can say a newer one exists.
RELEASE_HEADER = "X-Matrix-Release"
# (prefix, logged name) -> [time last logged, number skipped since]; at most a handful of entries.
_failures = {}
# Why an update request is refused, by the Updater's state; the state "idle" or an unknown one gets _UPDATE_REFUSED.
_UPDATE_REFUSALS = {
    "disabled": "updating is switched off",
    "usb": "the flash belongs to a computer over USB",
    "pending": "an installed release is waiting to confirm itself",
}
_UPDATE_REFUSED = "the board did not accept the request"
_ANY_METHOD = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]


def _same(given, expected):
    """Whether two strings are equal, taking as long for a wrong guess as for a right one.

    CircuitPython has no hmac.compare_digest, so this loops over every byte of `expected` and combines the
    differences, instead of stopping at the first one.
    """
    given = given.encode("utf-8")
    expected = expected.encode("utf-8")
    difference = len(given) ^ len(expected)
    for index in range(len(expected)):
        difference |= (given[index] if index < len(given) else 0) ^ expected[index]
    return difference == 0


def _authorized(request, expected_token):
    """Whether the request carries `Authorization: Bearer <token>` with exactly the expected token.

    Only that header is read: a token in the URL, a bare token and any other scheme are all refused.
    """
    header = request.headers.get("Authorization", "")
    return header.startswith(_BEARER) and _same(header[len(_BEARER) :], expected_token)


def _usable(token):
    """Whether token is text of at least MIN_TOKEN_CHARS characters."""
    return isinstance(token, str) and len(token) >= MIN_TOKEN_CHARS


def _int_param(request, name, minimum):
    """The query parameter `name` as a whole number of at least `minimum`, or None when it is absent.

    Raises ValueError, whose message names the parameter, when the value is longer than _MAX_PARAM_CHARS
    characters, is not a whole number (int() raising ValueError or OverflowError), or is below `minimum`.
    """
    raw = request.query_params.get(name)
    if raw is None:
        return None
    # A very long number is refused before int() sees it: a build without big integers raises OverflowError.
    if len(raw) > _MAX_PARAM_CHARS:
        raise ValueError(f"{name} must be a whole number of at most {_MAX_PARAM_CHARS} characters")
    try:
        value = int(raw)
    except (ValueError, OverflowError):
        raise ValueError(f"{name} must be a whole number")
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    return value


def _is_release(tag):
    """Whether `tag` is a release tag such as "v0.4.0", the only text sent in the release header."""
    try:
        parse_version(tag)
    except ValueError:
        return False
    return True


def _json_error(request, status, message, headers=None):
    """A JSON answer {"error": message} with the given (code, reason) status and an optional `headers` dict."""
    return JSONResponse(request, {"error": message}, status=status, headers=headers)


def _read_json(request, headers=None):
    """The request body parsed as JSON: (value, None), or (None, the 400 or 413 answer to send instead).

    The answer carries `headers` (a dict or None). A body over MAX_BODY_BYTES gets 413. A body that cannot be parsed,
    including one nested too deeply or too large for the heap, gets 400 with the fixed message "the body must be JSON",
    which never quotes the body.
    """
    raw = request.body if request.body is not None else ""
    if len(raw) > MAX_BODY_BYTES:
        return None, _json_error(
            request, (413, "Payload Too Large"), f"the body is larger than {MAX_BODY_BYTES} bytes", headers
        )
    try:
        text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw
        return json.loads(text), None
    except (ValueError, RuntimeError, MemoryError):  # includes UnicodeError and nesting too deep; the message is fixed
        return None, _json_error(request, (400, "Bad Request"), "the body must be JSON", headers)


def _check_candidate(request, running, validate, log_line, headers=None):
    """Read a configuration from the body, put the unchanged secrets back and check it.

    Returns (config, errors, answer). answer is the 400 or 413 to send when the body cannot be read, or the 400 with
    "the configuration is too complex to check" when restoring or checking it raises RuntimeError or MemoryError (the
    error type is logged); otherwise None, and config and errors are None when answer is set. errors is the list of
    (path, message) problems, empty when the configuration is acceptable. A missing or short control_api.token is
    reported as well, since the API could not start without one. `headers` is put on every answer built here.
    """
    body, answer = _read_json(request, headers)
    if answer is not None:
        return None, None, answer
    try:
        config, errors = restore_hidden(body, running)
        # A placeholder that could not be restored would also fail the checks on the value, so report it once.
        restore_paths = [path for path, _message in errors]
        errors = errors + [error for error in validate(config) if error[0] not in restore_paths]
    except (RuntimeError, MemoryError) as error:  # a configuration nested too deeply, or too large for the heap
        log_line(f"control: config check failed ({type(error).__name__})")
        return (
            None,
            None,
            _json_error(request, (400, "Bad Request"), "the configuration is too complex to check", headers),
        )
    if isinstance(config, dict) and not any(path == "control_api.token" for path, _message in errors):
        control = config.get("control_api")
        if not _usable(control.get("token") if isinstance(control, dict) else None):
            message = f"is required: the API does not start without a token of at least {MIN_TOKEN_CHARS} characters"
            errors.append(("control_api.token", message))
    return config, errors, None


def _errors_answer(request, errors, headers=None):
    """The 422 answer listing each problem as {"path", "message"}, with the optional `headers` dict."""
    return JSONResponse(
        request,
        {"errors": [{"path": path, "message": message} for path, message in errors]},
        status=(422, "Unprocessable Entity"),
        headers=headers,
    )


def poll_safely(server, log_line=log, clock=time.monotonic):
    """Serve pending requests with server.poll(), so that a bad request cannot stop the board.

    The library lets many errors from a malformed or dropped request escape poll(): a header line it cannot parse, a
    Content-Length that is not a number, a client that disconnects mid-answer, no memory for a body. Any of those
    would end code.py and freeze the panel, and a request that anyone on the network can send needs no token. They
    are caught and only the error's type is logged (see _log_failure), because a ValueError's arguments hold the raw
    request, which includes the Authorization header. A failure of the same type as the last is logged at most once every
    FAILURE_LOG_INTERVAL_S seconds, with a count of those skipped. Other exceptions are bugs and are left to stop
    the program.
    """
    try:
        server.poll()
    except (OSError, ValueError, RuntimeError, MemoryError) as error:
        _log_failure("control: request failed", error, log_line, clock())


def _log_failure(prefix, error, log_line, now):
    """Log "<prefix> (<error type>)", or count it as skipped when that same line was logged recently.

    A message in _STACK_MESSAGES follows the type, as in "(RuntimeError: pystack exhausted)"; no other one is logged.
    Each (prefix, logged name) is limited separately, so alternating types, or a flood of bad requests at poll(),
    cannot defeat the limit or hide a failure in a handler. A line is skipped while less than FAILURE_LOG_INTERVAL_S
    seconds have passed since that pair was last logged; the next one logged then reads ", N more" with the count.
    """
    name = type(error).__name__
    # Only a RuntimeError is turned into text: a ValueError can hold a whole request, too large to copy safely here.
    if isinstance(error, RuntimeError) and str(error) in _STACK_MESSAGES:
        name = f"{name}: {error}"
    seen = _failures.get((prefix, name))
    if seen is not None and now - seen[0] < FAILURE_LOG_INTERVAL_S:
        seen[1] += 1
        return
    more = f", {seen[1]} more" if seen is not None and seen[1] else ""
    log_line(f"{prefix} ({name}{more})")
    _failures[(prefix, name)] = [now, 0]


def start_api(server, host, port, log_line=log):
    """Start listening on host and port: True when it is up, False when the board cannot listen there.

    A port that is already in use, such as 80 with the web workflow on, fails with an OSError; the library raises
    a RuntimeError when the address cannot be resolved (Wi-Fi gone). MemoryError is caught the same way.
    The failure is logged by type and the board carries on without the API, so a configuration that passed
    validation cannot stop it booting.
    """
    try:
        server.start(host, port)
    except (OSError, RuntimeError, MemoryError) as error:
        log_line(f"control: API not started ({type(error).__name__})")
        return False
    log_line(f"control: API on port {port}")
    return True


def build_control_api(
    config,
    token,
    socket_pool,
    *,
    config_state,
    status,
    request_reload,
    request_reboot,
    request_update=lambda action: False,
    show_claude_usage=lambda five_hour, seven_day: False,
    release=None,
    save=save_config,
    validate=validate_config,
    log_buffer=BUFFER,
    log_line=log,
    clock=time.monotonic,
):
    """Serve the control API for the running `config`, or return None when `token` is not usable.

    Every request to a path the server routes needs `Authorization: Bearer <token>`; without it, or with another
    token, the answer is 401 with no body. A request the server has no route for, such as one to "/" (which the
    catch-all does not match) or one with a method outside the list below, gets the library's bare 404 and no token
    check. When `token` is not text of at least MIN_TOKEN_CHARS characters the API does not start: one line saying why
    is logged (never the token) and None is returned. Otherwise the configured Server is returned, not started.

    The paths are /versions and, under /v1: GET /status, GET and PUT /config, POST /config/validate, POST /reload,
    POST /reboot, POST /update/check, POST /update/apply, PUT /claude-usage and GET /log. Any other path or method
    answers 404 with the versions served, after the token check. `config` is the running configuration; it is never changed, and
    GET /config returns it with its secrets masked. `config_state` is "ok", or "fallback" when the board could not load
    config.json; it does not change while the board runs.
    `status()` returns a dict with circuitpython, uptime_s, free_kb, connections (outgoing: open and peak),
    current_app, config_state, config_error and update (the Updater's status), to which /status adds api_version and
    boot. `request_update(action)` is called with
    "check" or "apply" and returns whether the board took the request; it is acted on at the next pass of the main
    loop. `show_claude_usage(five_hour, seven_day)` is called with two whole percentages, or None for a limit with no
    value, and returns whether a claude_usage app took them. `release` is the release tag the board runs, such as "v0.4.0", or None. It is read once, as it only changes
    with a restart. When it is a release tag, every answer to a request that had the token carries it in the
    RELEASE_HEADER header; otherwise no answer has that header, so only a release tag is ever sent in one.
    `save(config, backup=True)` writes a configuration and raises ConfigWriteError when it cannot.
    `request_reload()` is called by the handler to ask for a reload; the board reloads once the answer has been sent.
    `request_reboot()` is called by the handler to ask for a reboot, a full reset that runs boot.py again, made in the
    same way.
    `validate(config)` returns a list of (path, message). `log_buffer` is what /log serves, `log_line` logs a line, and
    `clock` times the limit on repeated failure lines. `socket_pool` is the socketpool.SocketPool the server listens
    on.

    A handler that raises OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError or MemoryError is
    answered 500 {"error": "the request failed"}, and its type is logged by _log_failure, as in poll_safely.
    Any other exception from a handler is not caught here.
    """
    if not _usable(token):
        log_line(f"control: API disabled: control_api.token must be text of at least {MIN_TOKEN_CHARS} characters")
        return None
    # No root_path: with one, the server answers any GET that matches no route with that file, so "/"
    # would hand out settings.toml (the WiFi password) and config.json (the API keys) to the network.
    server = Server(socket_pool, debug=False)
    server.socket_timeout = SOCKET_TIMEOUT_S
    # Sent with every answer to a request that had the token: the release the board runs, when it is a release tag.
    headers = {RELEASE_HEADER: release} if _is_release(release) else None

    def reply(request, data, status=(200, "OK")):
        """A JSON answer, with the release header when the board has a release tag."""
        return JSONResponse(request, data, status=status, headers=headers)

    def fail(request, status, message):
        """A JSON answer {"error": message}, with the release header when the board has a release tag."""
        return _json_error(request, status, message, headers)

    def guarded(path, methods):
        """Register a handler for path that runs only for a request with the token."""

        def register(handler):
            def checked(request: Request):
                if not _authorized(request, token):
                    return Response(request, "", status=(401, "Unauthorized"))
                try:
                    return handler(request)
                except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, MemoryError) as error:
                    # The library re-raises a handler's exception out of poll(); answer it here instead, by type.
                    _log_failure(f"control: handler failed on {path}", error, log_line, clock())
                    return fail(request, (500, "Internal Server Error"), "the request failed")

            server.route(path, methods)(checked)
            return handler

        return register

    @guarded("/versions", ["GET"])
    def get_versions(request):
        """GET /versions: the API versions this board serves."""
        return reply(request, {"versions": API_VERSIONS, "latest": _LATEST})

    @guarded("/v1/status", ["GET"])
    def get_status(request):
        """GET /v1/status: the state of the board, from status() with api_version and the boot identifier."""
        answer = {"api_version": _LATEST}
        answer.update(status())
        answer["boot"] = log_buffer.boot
        return reply(request, answer)

    @guarded("/v1/config", ["GET"])
    def get_config(request):
        """GET /v1/config: the running configuration with every secret replaced by "<hidden>"."""
        return reply(request, mask_config(config))

    @guarded("/v1/config/validate", ["POST"])
    def post_validate(request):
        """POST /v1/config/validate: check a configuration without writing it: 200 {"valid": true}, or 422.

        A body that is not JSON gets 400, and one over MAX_BODY_BYTES gets 413.
        """
        _candidate, errors, answer = _check_candidate(request, config, validate, log_line, headers)
        if answer is not None:
            return answer
        if errors:
            return _errors_answer(request, errors, headers)
        return reply(request, {"valid": True})

    @guarded("/v1/config", ["PUT"])
    def put_config(request):
        """PUT /v1/config: replace the configuration and reload.

        The body is a whole configuration, in which a secret that is still "<hidden>" keeps its running value. A
        configuration with problems gets 422 and every problem, and nothing is written. One the flash will not take
        gets 409 and the running configuration is unchanged. If the final rename fails, a complete config.json.new is
        kept for the next start. A body that is not JSON gets 400, and one over MAX_BODY_BYTES gets 413. Otherwise the
        answer is 200 {"applied": true, "reloading": true}, and the reload is requested once the new file is saved.
        When the board runs a fallback, the file it failed to load does not replace the backup.

        status() is not called here: it works out the app on screen, and from inside this handler that can run the
        board out of stack.
        """
        candidate, errors, answer = _check_candidate(request, config, validate, log_line, headers)
        if answer is not None:
            return answer
        if errors:
            plural = "" if len(errors) == 1 else "s"
            log_line(f"control: config rejected, {len(errors)} error{plural}")
            return _errors_answer(request, errors, headers)
        try:
            save(candidate, backup=config_state == "ok")
        except ConfigWriteError as error:
            log_line(f"control: config not saved, {error}")
            return fail(request, (409, "Conflict"), str(error))
        request_reload()  # before the log line, so that nothing that fails there can lose the reload
        log_line("control: config applied")
        return reply(request, {"applied": True, "reloading": True})

    @guarded("/v1/reload", ["POST"])
    def post_reload(request):
        """POST /v1/reload: answer 202 and ask for a reload."""
        log_line("control: reload requested")
        request_reload()
        return reply(request, {"reloading": True}, status=(202, "Accepted"))

    def update_request(request, action):
        """The answer to a request to check for, or install, an update: 202, or 409 with the reason it was refused."""
        if request_update(action):
            log_line(f"control: update {action} requested")
            return reply(request, {"requested": action}, status=(202, "Accepted"))
        state = (status().get("update") or {}).get("state")
        return fail(request, (409, "Conflict"), _UPDATE_REFUSALS.get(state, _UPDATE_REFUSED))

    @guarded("/v1/reboot", ["POST"])
    def post_reboot(request):
        """POST /v1/reboot: answer 202 and ask for a reboot, which runs boot.py again, unlike a reload.

        Answers 409 while an installed release is waiting to confirm itself: every power-up counts towards the boots
        it is given (see recovery.py), so two reboots in its first minute would roll back a release that works.
        """
        if (status().get("update") or {}).get("state") == "pending":
            return fail(request, (409, "Conflict"), _UPDATE_REFUSALS["pending"])
        log_line("control: reboot requested")
        request_reboot()
        return reply(request, {"rebooting": True}, status=(202, "Accepted"))

    @guarded("/v1/update/check", ["POST"])
    def post_update_check(request):
        """POST /v1/update/check: ask the board to look for a newer release; 202, or 409 when it cannot update."""
        return update_request(request, "check")

    @guarded("/v1/update/apply", ["POST"])
    def post_update_apply(request):
        """POST /v1/update/apply: ask the board to install the latest release now, whatever the time of day; 202, or
        409 when it cannot update."""
        return update_request(request, "apply")

    @guarded("/v1/claude-usage", ["PUT"])
    def put_claude_usage(request):
        """PUT /v1/claude-usage: show how much of the Claude limits is used.

        The body is {"five_hour": 23, "seven_day": 41}; each is a percentage of 0 or more, or null or absent when it
        has no value, and the two replace the last ones sent. Answers 200 with {"shown": false} when no claude_usage
        app is configured, 422 naming each bad value, in which case nothing changes, 400 for a body that is not JSON
        and 413 for one over MAX_BODY_BYTES. Nothing is written to flash or, as it is sent every few minutes, logged.
        """
        body, answer = _read_json(request, headers)
        if answer is not None:
            return answer
        usage, errors = check_usage(body)
        if errors:
            return _errors_answer(request, errors, headers)
        return reply(request, {"shown": show_claude_usage(usage[0], usage[1])})

    @guarded("/v1/log", ["GET"])
    def get_log(request):
        """Answers GET /v1/log with the lines from log_buffer.

        Optional query parameters: `since` (a whole number, 0 or more) and `limit` (a whole number, 1 or more;
        values above the capacity are clamped by LogBuffer.read rather than refused). A bad value gets
        400 Bad Request with {"error": "<name> must be ..."}. Otherwise the 200 response is the JSON from
        LogBuffer.read.
        """
        try:
            since = _int_param(request, "since", 0)
            limit = _int_param(request, "limit", 1)
        except ValueError as error:
            return fail(request, (400, "Bad Request"), str(error))
        return reply(request, log_buffer.read(since, limit))

    # Registered last: the server uses the first route that matches, so this takes only what no route above does.
    @guarded("/....", _ANY_METHOD)
    def not_found(request):
        """Any other path or method: 404 with the versions served, so that a client can see what to ask for."""
        return reply(request, {"error": "not found", "versions": API_VERSIONS}, status=(404, "Not Found"))

    return server
