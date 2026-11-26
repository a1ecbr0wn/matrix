# What the control API sends in place of a secret, and accepts back to mean "leave it as it is".
HIDDEN = "<hidden>"


def _copy(value):
    """A deep copy of JSON-like data; CircuitPython has no copy module."""
    if isinstance(value, dict):
        return {key: _copy(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_copy(item) for item in value]
    return value


def _entries(config):
    """The app entries as (list key, list), reading "app" or else the old name "cycle", or (None, [])."""
    for key in ("app", "cycle"):
        if isinstance(config.get(key), list):
            return key, config[key]
    return None, []


def _slots(config):
    """Every place a secret can be: (container, key, path, kind, entry index) for each one that exists.

    The secrets are api_keys.<each>, control_api.token and the password of a wifi_qr entry. kind is "key" for the
    first two and "entry" for a password; for an entry, the index is its position in the list, and the path names it
    by its name when it has a valid text name and by its position otherwise.
    """
    slots = []
    api_keys = config.get("api_keys")
    if isinstance(api_keys, dict):
        slots.extend((api_keys, key, "api_keys." + key, "key", None) for key in list(api_keys))
    control = config.get("control_api")
    if isinstance(control, dict) and "token" in control:
        slots.append((control, "token", "control_api.token", "key", None))
    list_key, entries = _entries(config)
    for index, entry in enumerate(entries):
        if isinstance(entry, dict) and entry.get("type") == "wifi_qr" and "password" in entry:
            name = entry.get("name")
            label = f"{list_key}.{name}" if isinstance(name, str) and name else f"{list_key}[{index}]"
            slots.append((entry, "password", label + ".password", "entry", index))
    return slots


def mask_config(config):
    """A copy of config with every secret that is set (not None, not "") replaced by HIDDEN.

    config itself is not changed and the copy shares nothing with it. A value that is not an object is returned as it
    is, and a section of an unexpected type is left as it is.
    """
    if not isinstance(config, dict):
        return config
    masked = _copy(config)
    for container, key, _path, _kind, _index in _slots(masked):
        if container[key] not in (None, ""):
            container[key] = HIDDEN
    return masked


def _running_secret(running, slot_kind, key, path, entry, index):
    """The value the running configuration holds for a secret, or None when it holds none.

    A key secret is looked up by its path. A wifi_qr password is looked up in the running entry with the same name,
    or, when the new entry has no name, in the running entry at the same position if that has no name and is also a
    wifi_qr entry.
    """
    if not isinstance(running, dict):
        return None
    if slot_kind == "key":
        section = running.get("api_keys" if path.startswith("api_keys.") else "control_api")
        return section.get(key) if isinstance(section, dict) else None
    _list_key, entries = _entries(running)
    name = entry.get("name")
    if isinstance(name, str) and name:
        matches = [e for e in entries if isinstance(e, dict) and e.get("name") == name and e.get("type") == "wifi_qr"]
        return matches[0].get("password") if matches else None
    if index < len(entries):
        same = entries[index]
        if isinstance(same, dict) and not same.get("name") and same.get("type") == "wifi_qr":
            return same.get("password")
    return None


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
    for container, key, path, kind, index in _slots(restored):
        if container[key] != HIDDEN:
            continue
        value = _running_secret(running, kind, key, path, container, index)
        if value in (None, ""):
            errors.append((path, "has no value to keep"))
        else:
            container[key] = value
    return restored, errors
