"""Masking of the secrets in the configuration, for the control API.

The secrets are api_keys.<each> and control_api.token. A wifi_qr password is not a secret: the panel shows it as text,
so anyone who can see the panel can read it, and it is not masked.
"""

# What the control API sends in place of a secret, and accepts back to mean "leave it as it is".
HIDDEN = "<hidden>"


def _copy(value):
    """A deep copy of JSON-like data; CircuitPython has no copy module."""
    if isinstance(value, dict):
        return {key: _copy(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_copy(item) for item in value]
    return value


def _slots(config):
    """Every place a secret can be: (container, key, path) for each one that exists.

    The secrets are api_keys.<each> and control_api.token. A wifi_qr password is not one: the panel shows it to anyone
    who can see the panel.
    """
    slots = []
    api_keys = config.get("api_keys")
    if isinstance(api_keys, dict):
        slots.extend((api_keys, key, "api_keys." + key) for key in list(api_keys))
    control = config.get("control_api")
    if isinstance(control, dict) and "token" in control:
        slots.append((control, "token", "control_api.token"))
    return slots


def mask_config(config):
    """A copy of config with every secret that is set (not None, not "") replaced by HIDDEN.

    config itself is not changed and the copy shares nothing with it. A value that is not an object is returned as it
    is, and a section of an unexpected type is left as it is.
    """
    if not isinstance(config, dict):
        return config
    masked = _copy(config)
    for container, key, _path in _slots(masked):
        if container[key] not in (None, ""):
            container[key] = HIDDEN
    return masked


def _running_secret(running, path):
    """The value the running configuration holds for the secret at path, or None when it holds none."""
    if not isinstance(running, dict):
        return None
    section = running.get("api_keys" if path.startswith("api_keys.") else "control_api")
    return section.get(path.split(".", 1)[1]) if isinstance(section, dict) else None


def restore_hidden(new, running):
    """A copy of new in which each secret still set to HIDDEN takes its value from running, with the problems found.

    Returns (config, errors), errors being (path, "has no value to keep") for a placeholder with no running value to
    stand for; that placeholder is left in the copy. A secret with any other value is a new value and is kept. A
    value that is not an object is returned as it is, with no errors. Neither new nor running is changed.
    """
    if not isinstance(new, dict):
        return new, []
    restored = _copy(new)
    errors = []
    for container, key, path in _slots(restored):
        if container[key] != HIDDEN:
            continue
        value = _running_secret(running, path)
        if value in (None, ""):
            errors.append((path, "has no value to keep"))
        else:
            container[key] = value
    return restored, errors
