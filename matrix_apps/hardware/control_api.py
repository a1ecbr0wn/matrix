import json

from adafruit_httpserver import Server, Request, Response, JSONResponse

from ..core.config import deep_merge_config

OVERRIDES_PATH = "/config_overrides.json"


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


def build_control_api(base_config, expected_token, on_config_changed, socket_pool):
    """Wires up GET/POST /config against `base_config` (config.json) layered with
    config_overrides.json. on_config_changed(new_effective_config) is called
    immediately whenever POST /config successfully applies a deep-merged update.
    socket_pool is the socketpool.SocketPool the server listens on."""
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

    return server
