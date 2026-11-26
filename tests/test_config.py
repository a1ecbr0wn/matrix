import pytest

from matrix_apps.core.config import app_entries, deep_merge_config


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
    base = {"app": [{"type": "weather", "location": "London,UK"}]}
    overrides = {"app": [{"type": "bus", "stop_id": "123"}]}
    merged = deep_merge_config(base, overrides)
    assert merged["app"] == [{"type": "bus", "stop_id": "123"}]


def test_deeply_nested_override():
    base = {"apps": {"football": {"team_id": "xxx", "team_label": "AFCW"}}}
    overrides = {"apps": {"football": {"team_label": "NEW"}}}
    merged = deep_merge_config(base, overrides)
    assert merged == {"apps": {"football": {"team_id": "xxx", "team_label": "NEW"}}}


ENTRY = {"type": "weather", "location": "London,UK"}
OTHER = {"type": "bus", "stop_id": "123", "line": "94"}


def test_app_entries_reads_the_app_list(capsys):
    assert app_entries({"app": [ENTRY, OTHER]}) == [ENTRY, OTHER]
    assert capsys.readouterr().out == ""


def test_app_entries_accepts_the_old_name_cycle_and_logs_it(capsys):
    assert app_entries({"cycle": [ENTRY]}) == [ENTRY]
    assert capsys.readouterr().out.endswith('config: "cycle" is the old name of "app"\n')


def test_app_entries_is_empty_when_neither_is_present_or_the_list_is_empty():
    assert app_entries({}) == []
    assert app_entries({"app": []}) == []


def test_app_entries_rejects_both_names_and_names_them():
    with pytest.raises(ValueError, match='"app" and "cycle"'):
        app_entries({"app": [ENTRY], "cycle": [OTHER]})


@pytest.mark.parametrize("value", [{}, "weather", 5, None])
def test_app_entries_rejects_a_value_that_is_not_a_list(value):
    with pytest.raises(ValueError, match="app must be a list"):
        app_entries({"app": value})


def test_app_entries_names_the_old_key_when_it_is_the_one_that_is_not_a_list():
    with pytest.raises(ValueError, match="cycle must be a list"):
        app_entries({"cycle": "weather"})
