import json

from adafruit_httpserver import Server, Request, Response, JSONResponse

from ..core.config import deep_merge_config
from ..core.log import BUFFER

OVERRIDES_PATH = "/config_overrides.json"
# The most characters a numeric query parameter such as `since` may have.
_MAX_PARAM_CHARS = 10


def load_overrides():
    try:
        with open(OVERRIDES_PATH, "r") as f:
            return json.load(f)
    except OSError:
        return {}


def save_overrides(overrides):
    with open(OVERRIDES_PATH, "w") as f:
        json.dump(overrides, f)


def _check_token(request, expected_token):
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    if not token:
        token = request.query_params.get("token", "")
    return token == expected_token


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
        raise ValueError("%s must be a whole number of at most %d characters" % (name, _MAX_PARAM_CHARS))
    try:
        value = int(raw)
    except (ValueError, OverflowError):
        raise ValueError("%s must be a whole number" % name)
    if value < minimum:
        raise ValueError("%s must be at least %d" % (name, minimum))
    return value


def build_control_api(base_config, expected_token, on_config_changed, socket_pool, log_buffer=BUFFER):
    """Wires up GET/POST /config against `base_config` (config.json) layered with
    config_overrides.json. on_config_changed(new_effective_config) is called
    immediately whenever POST /config successfully applies a deep-merged update.
    expected_token is the token a request must carry: in the Authorization header (the text "Bearer " is
    removed, so a bare token also works) or, when the header gives none, in the `token` query parameter.
    A request to /config or /v1/log without the token, or with a wrong one, gets 403 Forbidden.
    GET /v1/log serves `log_buffer` (a LogBuffer, default BUFFER) through LogBuffer.read; see get_log.
    socket_pool is the socketpool.SocketPool the server listens on.
    Returns the configured Server; this function does not start it."""
    # No root_path: with one, the server answers any GET that matches no route with that file, so "/"
    # would hand out settings.toml (the WiFi password) and config.json (the API keys) to the network.
    server = Server(socket_pool, debug=False)
    state = {"effective_config": deep_merge_config(base_config, load_overrides())}

    @server.route("/config", methods=["GET"])
    def get_config(request: Request):
        if not _check_token(request, expected_token):
            return Response(request, "Forbidden", status=(403, "Forbidden"))
        return JSONResponse(request, state["effective_config"])

    @server.route("/config", methods=["POST"])
    def post_config(request: Request):
        if not _check_token(request, expected_token):
            return Response(request, "Forbidden", status=(403, "Forbidden"))
        body = json.loads(request.body)
        overrides = deep_merge_config(load_overrides(), body)
        save_overrides(overrides)
        state["effective_config"] = deep_merge_config(base_config, overrides)
        on_config_changed(state["effective_config"])
        return JSONResponse(request, state["effective_config"])

    @server.route("/v1/log", methods=["GET"])
    def get_log(request: Request):
        """Answers GET /v1/log with the lines from log_buffer, after the token check.

        Optional query parameters: `since` (a whole number, 0 or more) and `limit` (a whole number, 1 or more;
        values above the capacity are clamped by LogBuffer.read rather than refused). A bad value gets
        400 Bad Request with {"error": "<name> must be ..."}. Otherwise the 200 response is the JSON from
        LogBuffer.read. A request without the token gets 403 Forbidden, whatever the parameters.
        """
        if not _check_token(request, expected_token):
            return Response(request, "Forbidden", status=(403, "Forbidden"))
        try:
            since = _int_param(request, "since", 0)
            limit = _int_param(request, "limit", 1)
        except ValueError as error:
            return JSONResponse(request, {"error": str(error)}, status=(400, "Bad Request"))
        return JSONResponse(request, log_buffer.read(since, limit))

    return server
