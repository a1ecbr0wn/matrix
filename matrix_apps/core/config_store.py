import json
import os

from .config_validation import MIN_TOKEN_CHARS
from .log import log as _log

CONFIG_PATH = "/config.json"
_BACKUP_SUFFIX = ".bak"
_NEW_SUFFIX = ".new"
# errno of a write to a flash the board may not write to: boot.py left it to a computer (usb_edit, or the button held).
# _describe words it as the 409 reason: "the flash is read-only: the drive is set up for editing from a computer
# (usb_edit, or the button held at power-up)".
_EROFS = 30
# The reason given when config.json does not exist; start-up looks for config.json.new on it.
_MISSING_REASON = "config.json is missing"
# What can go wrong while writing or renaming besides the flash itself: json.dumps and the filesystem layer can fail
# for want of memory, or from nesting that is too deep.
_WRITE_ERRORS = (OSError, ValueError, TypeError, RuntimeError, MemoryError)
# Longest reason kept, so that it fits a log line and the status answer.
_MAX_REASON_CHARS = 160

# What runs when neither config.json nor its backup can be used: the clock alone, in UTC, with no apps.
_MINIMAL = '{"local_clock": {"tz": "UTC", "label": "UTC"}, "app": []}'
MINIMAL_CONFIG = json.loads(_MINIMAL)


class ConfigWriteError(Exception):
    """The configuration could not be written; the message says why and never quotes the configuration."""


def _remove(path):
    """Delete a file, ignoring that it is missing or cannot be deleted."""
    try:
        os.remove(path)
    except OSError:
        pass


def _exists(path):
    """Whether a file exists at path; any error from os.stat, not only a missing file, counts as absent."""
    try:
        os.stat(path)
    except OSError:
        return False
    return True


def _describe(error):
    """Words for a failed write, as the 409 reason: the read-only flash in plain terms, else the error number or
    "unknown"."""
    code = error.args[0] if error.args and isinstance(error.args[0], int) else None
    if code == _EROFS:
        return (
            "the flash is read-only: the drive is set up for editing from a computer "
            "(usb_edit, or the button held at power-up)"
        )
    return f"the configuration could not be written (error {code if code is not None else 'unknown'})"


def save_config(config, path=CONFIG_PATH, backup=True):
    """Write config as the file at path, keeping the file it replaces as path + ".bak" when backup is true.

    The new text goes to path + ".new" first, so a failure while writing leaves the current file untouched and
    removes the new one. Then the old backup is removed, the current file is renamed to the backup (or deleted when
    backup is false), and the new file is renamed into place; the board's filesystem will not rename over an existing
    file, which is why the removals. A failure in those removals or renames removes the new file. Between the renames
    path does not exist, and start-up then reads the complete path + ".new" (see load_startup_config). A failure in
    the final rename renames the backup back, keeps the new file, and raises. Pass backup=False when the current file
    is not one worth keeping, such as when it is the one that failed to load. Raises ConfigWriteError on any OSError,
    and also on ValueError, TypeError, RuntimeError or MemoryError while the new file is being written, since
    json.dumps can raise those. The new file is removed in either case.
    """
    new_path = path + _NEW_SUFFIX
    backup_path = path + _BACKUP_SUFFIX
    try:
        with open(new_path, "w") as f:
            f.write(json.dumps(config))
    except _WRITE_ERRORS as error:
        _remove(new_path)
        raise ConfigWriteError(_describe(error))
    try:
        had_current = _exists(path)
        if had_current and backup:
            _remove(backup_path)
            os.rename(path, backup_path)
        elif had_current:
            os.remove(path)
    except _WRITE_ERRORS as error:
        _remove(new_path)
        raise ConfigWriteError(_describe(error))
    try:
        os.rename(new_path, path)
    except _WRITE_ERRORS as error:
        # The new file is complete, so it stays for start-up; only the old file needs to come back.
        if had_current and backup:
            try:
                os.rename(backup_path, path)
            except _WRITE_ERRORS:
                pass
        raise ConfigWriteError(_describe(error))


def _problem(file_name, validate, path):
    """Read and validate one configuration file: (config, None) when it is usable, else (None, reason).

    A reason is one of "<file> is missing", "<file> cannot be read", "<file> is not valid JSON",
    "<file> could not be checked (<error type>)" when validate itself fails, or "<file> is invalid: <path>
    <message>" for the first validation error, with " (and N more)" when there are others, all cut to
    _MAX_REASON_CHARS characters.
    """
    try:
        with open(path, "r") as f:
            text = f.read()
    except OSError as error:
        if error.args and error.args[0] == 2:
            return None, f"{file_name} is missing"  # for config.json this is _MISSING_REASON
        return None, f"{file_name} cannot be read"
    except (ValueError, MemoryError):  # text that is not UTF-8, or too large to hold
        return None, f"{file_name} cannot be read"
    try:
        config = json.loads(text)
    except (ValueError, RuntimeError, MemoryError):  # RuntimeError: nested too deeply
        return None, f"{file_name} is not valid JSON"
    try:
        errors = validate(config)
    except (ValueError, TypeError, KeyError, AttributeError, RuntimeError, MemoryError) as error:
        return None, f"{file_name} could not be checked ({type(error).__name__})"
    if errors:
        first_path, first_message = errors[0]
        reason = f"{file_name} is invalid: {first_path} {first_message}"
        if len(errors) > 1:
            reason += f" (and {len(errors) - 1} more)"
        return None, reason[:_MAX_REASON_CHARS]
    return config, None


def _salvaged_control_api(paths):
    """The control_api section, token and port, of the first file in paths that parses and holds a usable token.

    A file can fail validation for a reason that has nothing to do with the API, so its token still lets the owner
    reach the board and replace it. A token from the backup may be one the owner has since replaced; it is used
    only when nothing else is usable. Returns {} when no file gives a token of at least MIN_TOKEN_CHARS characters.
    A port is kept only when it is a whole number from 1 to 65535.
    """
    for file_path in paths:
        try:
            with open(file_path, "r") as f:
                control = json.loads(f.read()).get("control_api")
        except (OSError, ValueError, AttributeError, RuntimeError, MemoryError):
            continue
        token = control.get("token") if isinstance(control, dict) else None
        if isinstance(token, str) and len(token) >= MIN_TOKEN_CHARS:
            salvaged = {"token": token}
            port = control.get("port")
            if isinstance(port, int) and not isinstance(port, bool) and 1 <= port <= 65535:
                salvaged["port"] = port
            return salvaged
    return {}


def load_startup_config(validate, path=CONFIG_PATH, log=_log):
    """Load the configuration to run: (config, state, error), state being "ok" or "fallback".

    config.json is used when it can be read, is valid JSON and has no errors from validate(config), a list of
    (path, message). Otherwise the reason is logged and a fallback is tried in the same way: when config.json is
    missing, first config.json.new, which is complete when config.json is missing because a save was cut short
    between its two renames; then config.json.bak. A fallback gives state "fallback" and the reason as error. When
    nothing is usable the minimal clock-only MINIMAL_CONFIG (a fresh copy) runs, with both reasons in error. It
    carries the control_api token (and port) of whichever file still parses and has a usable one, so the API stays
    up and the configuration can be replaced over the network; when no file gives a token the API is off, since it
    never runs without one, and the files are replaced over USB. Reasons name the file and the problem; a
    validation message can quote a setting's value, as validate_config's messages do.
    """
    config, reason = _problem("config.json", validate, path)
    if reason is None:
        return config, "ok", None
    log(f"config: {reason}, using the fallback")
    if reason == _MISSING_REASON:
        interrupted, interrupted_reason = _problem("config.json.new", validate, path + _NEW_SUFFIX)
        if interrupted_reason is None:
            return interrupted, "fallback", reason
    backup, backup_reason = _problem("config.json.bak", validate, path + _BACKUP_SUFFIX)
    if backup_reason is None:
        return backup, "fallback", reason
    log(f"config: {backup_reason}, no usable configuration")
    minimal = json.loads(_MINIMAL)
    control_api = _salvaged_control_api((path, path + _NEW_SUFFIX, path + _BACKUP_SUFFIX))
    if control_api:
        minimal["control_api"] = control_api
    return minimal, "fallback", f"{reason}; {backup_reason}; no usable configuration"
