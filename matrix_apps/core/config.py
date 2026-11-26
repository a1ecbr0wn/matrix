from .log import log

APP_KEY = "app"
# The earlier name of the app list, still accepted so an existing config.json keeps working.
OLD_APP_KEY = "cycle"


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
        raise ValueError("%s must be a list" % key)
    if key == OLD_APP_KEY:
        log('config: "cycle" is the old name of "app"')
    return entries


def deep_merge_config(base, overrides):
    """Layer `overrides` on top of `base`, recursing into nested dicts.

    Non-dict values in overrides (including lists like `app`) replace the
    corresponding base value wholesale rather than being merged element-by-element.
    """
    merged = dict(base)
    for key, value in overrides.items():
        base_value = merged.get(key)
        if isinstance(value, dict) and isinstance(base_value, dict):
            merged[key] = deep_merge_config(base_value, value)
        else:
            merged[key] = value
    return merged
