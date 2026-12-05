import pytest

from matrix_apps.core.config import app_entries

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
