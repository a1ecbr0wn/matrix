from .log import log

# The name the board takes on the network when the configuration sets none: it is reached as matrix-display.local.
DEFAULT_HOSTNAME = "matrix-display"
APP_KEY = "app"
# The earlier name of the app list, still accepted so an existing config.json keeps working.
OLD_APP_KEY = "cycle"


def hostname_of(config):
    """The configured hostname, or DEFAULT_HOSTNAME when there is none or it is empty."""
    return config.get("hostname") or DEFAULT_HOSTNAME


def app_entries(config):
    """The configured app entries: the list under "app", or under its old name "cycle", or [] when neither is set.

    Raises ValueError when both names are present or the value is not a list. A list read from "cycle" logs
    `config: "cycle" is the old name of "app"` once per call.
    """
    has_app = APP_KEY in config
    has_old = OLD_APP_KEY in config
    if has_app and has_old:
        raise ValueError('config has both "app" and "cycle"; "cycle" is the old name of "app", so keep one')
    key = APP_KEY if has_app else OLD_APP_KEY if has_old else None
    if key is None:
        return []
    entries = config[key]
    if not isinstance(entries, list):
        raise ValueError(f"{key} must be a list")  # noqa: TRY004 - callers catch ValueError
    if key == OLD_APP_KEY:
        log('config: "cycle" is the old name of "app"')
    return entries
