import math

from .app_registry import build_app
from .clock import check_timezone
from .color_order import check_brightness, check_color_mode
from .config import APP_KEY, OLD_APP_KEY
from .schedule import DAY_NAMES, check_night

_SECTIONS = ("local_clock", "display", "api_keys", "control_api", "update")
_NAME_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789-"
# The shortest control_api.token the board will start the API with.
MIN_TOKEN_CHARS = 16
_HOSTNAME_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"
_HOSTNAME_RULE = "must be 1 to 63 letters, digits and hyphens, and not start or end with a hyphen"
_REPO_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._"
_NAME_RULE = "must be lowercase letters, digits and hyphens, starting with a letter or digit"


def _valid_name(name):
    """True for text of lowercase letters, digits and hyphens that starts with a letter or digit."""
    return isinstance(name, str) and name != "" and name[0] != "-" and all(char in _NAME_CHARS for char in name)


def _valid_hostname(name):
    """True for 1 to 63 letters, digits and hyphens that neither start nor end with a hyphen."""
    return (
        0 < len(name) <= 63
        and name[0] != "-"
        and name[-1] != "-"
        and all(char in _HOSTNAME_CHARS for char in name)
    )


def _valid_repo(repo):
    """True for "owner/name": one slash, with non-empty letters, digits, hyphens, dots and underscores on each side."""
    if not isinstance(repo, str) or repo.count("/") != 1:
        return False
    return all(part and all(char in _REPO_CHARS for char in part) for part in repo.split("/"))


def _is_number(value):
    """True for a finite int or float that is not a bool; infinity (JSON 1e400) and NaN are refused."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    return math.isfinite(value)


def _is_hour(value):
    """True for a whole number from 0 to 23 that is not a bool."""
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 23


def _valid_days(days):
    """True for no days (None, "" or []), a list or tuple of DAY_NAMES, or a comma-separated string of them."""
    if not days:
        return True
    if isinstance(days, str):
        days = days.split(",")
    elif not isinstance(days, (list, tuple)):
        return False
    return all(isinstance(day, str) and day.strip() in DAY_NAMES for day in days)


def validate_config(config):
    """Check a whole configuration and return every problem as a list of (path, message), empty when it is valid.

    A path names the setting, such as "display.brightness", "app[2].station_id" or, for an app entry whose name is
    valid and not used by an earlier entry, "app.southfields". When the list is under the old key "cycle", the
    prefix is "cycle" instead, as in "cycle[2]" or "cycle.southfields". A configuration that is not an object gives
    the single path "". Errors come in this order: non-object sections, a bad hostname, a usb_edit that is not true
    or false, local_clock, display, control_api (token and port, see _check_control_api), update (enabled and repo), the app list (both keys
    present, or not a list), then each entry in list order, with its name checked first, then its schedule keys,
    then its type and settings. Each entry is built through build_app, so the app's own checks run: a ValueError
    message is returned unchanged, a missing setting gives "is required" at its path, a value of the wrong type
    (TypeError, AttributeError, IndexError, OverflowError) gives "has a value of the wrong type", text that cannot be
    encoded gives "has text that cannot be encoded", and a missing library gives "needs a library that is not
    installed".
    No exception text other than a ValueError's is returned, since it can quote a value. A host without
    adafruit_miniqr reports a wifi_qr entry as missing the library. The configuration is not changed.
    """
    if not isinstance(config, dict):
        return [("", "the configuration must be an object")]
    errors = []
    for section in _SECTIONS:
        if section in config and not isinstance(config[section], dict):
            errors.append((section, "must be an object"))
    if "hostname" in config:
        if not isinstance(config["hostname"], str):
            errors.append(("hostname", "must be text"))
        elif config["hostname"] and not _valid_hostname(config["hostname"]):
            errors.append(("hostname", _HOSTNAME_RULE))
    if "usb_edit" in config and not isinstance(config["usb_edit"], bool):
        errors.append(("usb_edit", "must be true or false"))
    local_tz = _check_local_clock(config, errors)
    _check_display(config, errors)
    _check_control_api(config, errors)
    _check_update(config, errors)
    api_keys = config["api_keys"] if isinstance(config.get("api_keys"), dict) else {}
    _check_apps(config, api_keys, local_tz, errors)
    return errors


def _check_local_clock(config, errors):
    """Add the problems with local_clock to errors and return its timezone, or None when there is no valid one."""
    if "local_clock" not in config:
        errors.append(("local_clock", "is required"))
        return None
    local_clock = config["local_clock"]
    if not isinstance(local_clock, dict):
        return None
    for key in ("tz", "label"):
        if key not in local_clock:
            errors.append(("local_clock." + key, "is required"))
        elif not isinstance(local_clock[key], str):
            errors.append(("local_clock." + key, "must be text"))
    if not isinstance(local_clock.get("tz"), str):
        return None
    try:
        return check_timezone(local_clock["tz"])
    except ValueError as error:
        errors.append(("local_clock.tz", str(error)))
        return None


def _check_control_api(config, errors):
    """Add the problems with control_api.token and control_api.port to errors.

    A token, when there is one, must be text of at least MIN_TOKEN_CHARS characters, since the board does not start
    the API with a shorter one; no token at all is valid and leaves the API off. A port must be a whole number from
    1 to 65535.
    """
    control = config.get("control_api")
    if not isinstance(control, dict):
        return
    if "token" in control:
        token = control["token"]
        if not isinstance(token, str):
            errors.append(("control_api.token", "must be text"))
        elif len(token) < MIN_TOKEN_CHARS:
            errors.append(("control_api.token", f"must be at least {MIN_TOKEN_CHARS} characters"))
    if "port" in control:
        port = control["port"]
        if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
            errors.append(("control_api.port", "must be a whole number from 1 to 65535"))


def _check_update(config, errors):
    """Add the problems with update.enabled (true or false) and update.repo (a GitHub "owner/name") to errors."""
    update = config.get("update")
    if not isinstance(update, dict):
        return
    if "enabled" in update and not isinstance(update["enabled"], bool):
        errors.append(("update.enabled", "must be true or false"))
    if "repo" in update and not _valid_repo(update["repo"]):
        errors.append(("update.repo", "must be a GitHub repository as owner/name"))


def _check_display(config, errors):
    """Add the problems with the display settings the board reads at start-up to errors.

    These are color_mode, brightness, night, app_cycle_interval and animation_fps (a number of 1 or more, which the
    board turns into an int) and off_start_hour and off_end_hour (null, or a whole hour from 0 to 23).
    """
    display = config.get("display")
    if not isinstance(display, dict):
        return
    for key, check in (("color_mode", check_color_mode), ("brightness", check_brightness), ("night", check_night)):
        if key in display:
            try:
                check(display[key])
            except ValueError as error:
                errors.append(("display." + key, str(error)))
    for key in ("app_cycle_interval", "animation_fps"):
        if key in display and not (_is_number(display[key]) and display[key] >= 1):
            errors.append(("display." + key, "must be a number of 1 or more"))
    for key in ("off_start_hour", "off_end_hour"):
        if display.get(key) is not None and not _is_hour(display[key]):
            errors.append(("display." + key, "must be a whole number of hours from 0 to 23, or null"))


def _check_apps(config, api_keys, local_tz, errors):
    """Add the problems with the app list (both keys present, or not a list) and with each entry to errors.

    The list is read from "app", or from "cycle" when "app" is absent, and paths use that key as their prefix.
    """
    key = APP_KEY if APP_KEY in config else OLD_APP_KEY if OLD_APP_KEY in config else None
    if key == APP_KEY and OLD_APP_KEY in config:
        errors.append((OLD_APP_KEY, 'cannot be used with "app"; "cycle" is the old name of "app"'))
    if key is None:
        return
    entries = config[key]
    if not isinstance(entries, list):
        errors.append((key, "must be a list"))
        return
    first_with_name = {}
    for index, entry in enumerate(entries):
        position = f"{key}[{index}]"
        if not isinstance(entry, dict):
            errors.append((position, "must be an object"))
            continue
        label = position
        if "name" in entry:
            name = entry["name"]
            if not _valid_name(name):
                errors.append((position + ".name", _NAME_RULE))
            elif name in first_with_name:
                errors.append((position + ".name", f"is already the name of {first_with_name[name]}"))
            else:
                first_with_name[name] = position
                label = f"{key}.{name}"
        _check_schedule(entry, label, errors)
        if "type" not in entry:
            errors.append((label + ".type", "is required"))
            continue
        try:
            build_app(entry, api_keys, local_tz)
        except UnicodeError:  # before ValueError, which it is a kind of; its own text quotes the character
            errors.append((label, "has text that cannot be encoded"))
        except KeyError as error:
            if error.args:
                errors.append((f"{label}.{error.args[0]}", "is required"))
            else:
                errors.append((label, "is missing a required setting"))
        except ValueError as error:
            errors.append((label, str(error)))
        except (TypeError, AttributeError, IndexError, OverflowError):
            errors.append((label, "has a value of the wrong type"))
        except ImportError as error:
            library = getattr(error, "name", None)
            errors.append((label, "needs a library that is not installed" + (f": {library}" if library else "")))


def _check_schedule(entry, label, errors):
    """Add the problems with an entry's cycle_seconds, active_days, active_start_hour and active_end_hour to errors.

    Each is optional and null counts as not set. The board only assigns them, so a bad value would fail later, in
    the display loop, and not at start-up.
    """
    seconds = entry.get("cycle_seconds")
    if seconds is not None and not (_is_number(seconds) and seconds > 0):
        errors.append((label + ".cycle_seconds", "must be a number of seconds above 0"))
    if not _valid_days(entry.get("active_days")):
        errors.append((label + ".active_days", "must be day names from MON to SUN, as a list or a comma-separated string"))
    for key in ("active_start_hour", "active_end_hour"):
        if entry.get(key) is not None and not _is_hour(entry[key]):
            errors.append((label + "." + key, "must be a whole number of hours from 0 to 23, or null"))
