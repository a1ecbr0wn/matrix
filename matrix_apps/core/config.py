def deep_merge_config(base, overrides):
    """Layer `overrides` on top of `base`, recursing into nested dicts.

    Non-dict values in overrides (including lists like `cycle`) replace the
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
