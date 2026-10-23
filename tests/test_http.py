from matrix_apps.core.http import build_url

BASE = "https://example.test/path"


def test_no_params_returns_base_unchanged():
    assert build_url(BASE, {}) == BASE


def test_single_param():
    assert build_url(BASE, {"a": "1"}) == BASE + "?a=1"


def test_multiple_params_keep_insertion_order():
    assert build_url(BASE, {"b": "2", "a": "1", "c": "3"}) == BASE + "?b=2&a=1&c=3"


def test_none_value_is_omitted():
    assert build_url(BASE, {"a": "1", "key": None, "b": "2"}) == BASE + "?a=1&b=2"


def test_all_none_values_return_base_unchanged():
    assert build_url(BASE, {"key": None}) == BASE


def test_non_string_values_are_converted():
    assert build_url(BASE, {"id": 42, "next": 1}) == BASE + "?id=42&next=1"


def test_unreserved_characters_are_left_alone():
    assert build_url(BASE, {"k": "AZaz09-._~"}) == BASE + "?k=AZaz09-._~"


def test_reserved_characters_are_percent_encoded():
    assert build_url(BASE, {"q": "London,UK"}) == BASE + "?q=London%2CUK"
    assert build_url(BASE, {"q": "a b"}) == BASE + "?q=a%20b"
    assert build_url(BASE, {"q": "a&b=c+d"}) == BASE + "?q=a%26b%3Dc%2Bd"


def test_keys_are_percent_encoded():
    assert build_url(BASE, {"a b": "1"}) == BASE + "?a%20b=1"


def test_non_ascii_is_encoded_as_utf8_bytes():
    assert build_url(BASE, {"q": "é"}) == BASE + "?q=%C3%A9"
