from matrix_apps.core.config import deep_merge_config


def test_overrides_win_over_base_scalars():
    base = {"a": 1, "b": 2}
    overrides = {"b": 3}
    assert deep_merge_config(base, overrides) == {"a": 1, "b": 3}


def test_no_overrides_returns_base_values():
    base = {"a": 1}
    assert deep_merge_config(base, {}) == {"a": 1}


def test_overrides_can_add_new_keys():
    base = {"a": 1}
    overrides = {"c": 9}
    assert deep_merge_config(base, overrides) == {"a": 1, "c": 9}


def test_nested_dict_partial_override_touches_only_that_leaf():
    base = {"display": {"brightness": 200, "animation_fps": 60}, "hostname": "matrix-display"}
    overrides = {"display": {"brightness": 128}}
    merged = deep_merge_config(base, overrides)
    assert merged == {
        "display": {"brightness": 128, "animation_fps": 60},
        "hostname": "matrix-display",
    }


def test_list_values_are_replaced_wholesale_not_merged():
    base = {"cycle": [{"type": "weather", "location": "London,UK"}]}
    overrides = {"cycle": [{"type": "bus", "stop_id": "123"}]}
    merged = deep_merge_config(base, overrides)
    assert merged["cycle"] == [{"type": "bus", "stop_id": "123"}]


def test_deeply_nested_override():
    base = {"apps": {"football": {"team_id": "xxx", "team_label": "AFCW"}}}
    overrides = {"apps": {"football": {"team_label": "NEW"}}}
    merged = deep_merge_config(base, overrides)
    assert merged == {"apps": {"football": {"team_id": "xxx", "team_label": "NEW"}}}
