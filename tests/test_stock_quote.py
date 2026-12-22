"""Tests for core.stock_quote: reading Yahoo's chart answer, the change on the day, and symbol handling."""

import json
from pathlib import Path

import pytest

from matrix_apps.core.stock_quote import (
    DOWN,
    FLAT,
    UP,
    Quote,
    change_percent,
    chart_url,
    check_symbol,
    direction,
    encode_symbol,
    parse_chart,
    ticker_text,
)

FIXTURES = Path(__file__).parent / "fixtures" / "yahoo"


def _load(name):
    return json.loads((FIXTURES / name).read_text())


def _quote(price, previous_close, decimals=2):
    return Quote(price, previous_close, "USD", decimals, [], (0, 1), (0, 1))


# --- parse_chart


def test_a_share_is_read_with_its_prices_series_and_sessions():
    quote = parse_chart(_load("tsla_15m.json"))
    assert quote.price == 391.54
    assert quote.previous_close == 393.33
    assert quote.currency == "USD"
    assert quote.decimals == 2
    assert len(quote.points) == 27
    # The series is the previous day's, because the market has not opened yet today: its own session is the one in
    # tradingPeriods, and currentTradingPeriod is the day after.
    assert quote.session == (1797863400, 1797886800)
    assert quote.current == (1797949800, 1797973200)
    assert quote.points[0][0] == quote.session[0]
    assert quote.points[-1][0] == quote.session[1]


def test_an_index_is_read_like_a_share():
    quote = parse_chart(_load("gspc_15m.json"))
    assert (quote.price, quote.previous_close, len(quote.points)) == (7349.16, 7301.33, 27)


def test_a_london_share_is_priced_in_pence_and_a_minute_with_no_trade_is_dropped():
    quote = parse_chart(_load("vod_l_15m.json"))
    assert quote.currency == "GBp"
    assert len(quote.points) == 7  # 8 timestamps, one of them with a null close
    assert all(close is not None for _time, close in quote.points)


def test_a_currency_pair_uses_the_price_hint_for_its_decimals():
    quote = parse_chart(_load("gbpusd_15m.json"))
    assert quote.decimals == 4
    assert quote.price == 1.2776
    assert len(quote.points) == 40  # 41 timestamps, one null


def test_a_one_day_answer_has_one_point():
    quote = parse_chart(_load("tsla_1d.json"))
    assert len(quote.points) == 1
    assert quote.price == 391.54


def test_an_unknown_symbol_is_refused_with_yahoos_reason():
    with pytest.raises(ValueError, match="Not Found"):
        parse_chart(_load("unknown_symbol.json"))


@pytest.mark.parametrize("data", [{}, {"chart": None}, {"chart": {"result": []}}, {"chart": {"result": None}}])
def test_an_answer_with_no_result_is_refused(data):
    with pytest.raises(ValueError):
        parse_chart(data)


@pytest.mark.parametrize("key", ["regularMarketPrice", "chartPreviousClose", "currency"])
def test_a_missing_field_is_refused(key):
    data = _load("tsla_15m.json")
    del data["chart"]["result"][0]["meta"][key]
    with pytest.raises(ValueError, match=key):
        parse_chart(data)


@pytest.mark.parametrize("key", ["regularMarketPrice", "chartPreviousClose"])
def test_a_null_price_is_refused(key):
    data = _load("tsla_15m.json")
    data["chart"]["result"][0]["meta"][key] = None
    with pytest.raises(ValueError, match=key):
        parse_chart(data)


def test_a_previous_close_of_zero_is_refused_because_the_change_cannot_be_worked_out():
    data = _load("tsla_15m.json")
    data["chart"]["result"][0]["meta"]["chartPreviousClose"] = 0
    with pytest.raises(ValueError, match="chartPreviousClose"):
        parse_chart(data)


def _no_closes(data):
    result = data["chart"]["result"][0]
    result["indicators"]["quote"][0]["close"] = [None] * len(result["timestamp"])
    return data


def test_a_series_with_no_usable_close_is_refused_by_default():
    with pytest.raises(ValueError, match="close"):
        parse_chart(_no_closes(_load("tsla_15m.json")))


def test_a_series_with_no_usable_close_is_allowed_when_only_the_prices_are_wanted():
    quote = parse_chart(_no_closes(_load("tsla_15m.json")), need_series=False)
    assert quote.points == []
    assert quote.price == 391.54


def test_an_answer_with_no_timestamps_has_no_series():
    data = _load("tsla_15m.json")
    del data["chart"]["result"][0]["timestamp"]
    with pytest.raises(ValueError, match="close"):
        parse_chart(data)
    assert parse_chart(data, need_series=False).points == []


def test_the_session_falls_back_to_the_current_period_when_the_series_has_none():
    data = _load("tsla_15m.json")
    del data["chart"]["result"][0]["meta"]["tradingPeriods"]
    assert parse_chart(data).session == (1797949800, 1797973200)


# --- change_percent and direction


def test_the_change_is_against_the_previous_close_as_a_percentage():
    assert change_percent(_quote(110, 100)) == pytest.approx(10.0)
    assert change_percent(_quote(90, 100)) == pytest.approx(-10.0)
    assert change_percent(parse_chart(_load("tsla_15m.json"))) == pytest.approx(-0.4551, abs=1e-4)


def test_a_price_above_the_previous_close_is_up_and_below_is_down():
    assert direction(_quote(101, 100), 1) == UP
    assert direction(_quote(99, 100), 1) == DOWN


def test_a_change_that_rounds_to_zero_at_the_shown_precision_is_flat():
    assert direction(_quote(100.004, 100), 2) == FLAT  # +0.004%, shown as 0.00
    assert direction(_quote(100.006, 100), 2) == UP  # +0.006%, shown as 0.01
    assert direction(_quote(100.04, 100), 1) == FLAT  # +0.04%, shown as 0.0
    assert direction(_quote(99.96, 100), 1) == FLAT
    assert direction(_quote(100, 100), 2) == FLAT


# --- symbols


@pytest.mark.parametrize("symbol", ["TSLA", "VOD.L", "^GSPC", "^FTSE", "^VIX", "GBPUSD=X", "GC=F", "BTC-USD", "brk-b"])
def test_every_kind_of_symbol_in_the_spec_is_accepted_unchanged(symbol):
    assert check_symbol(symbol) == symbol


@pytest.mark.parametrize(
    "symbol", ["", None, 5, ["TSLA"], "TS LA", "../x", "TSLA?x=1", "A/B", "A&B", "%5EGSPC", "é", "A" * 21]
)
def test_a_symbol_that_is_not_one_is_refused(symbol):
    with pytest.raises(ValueError):
        check_symbol(symbol)


@pytest.mark.parametrize(
    ("symbol", "encoded"),
    [("^GSPC", "%5EGSPC"), ("GBPUSD=X", "GBPUSD%3DX"), ("GC=F", "GC%3DF"), ("BTC-USD", "BTC-USD"), ("VOD.L", "VOD.L")],
)
def test_a_symbol_is_percent_encoded_for_the_path(symbol, encoded):
    assert encode_symbol(symbol) == encoded


def test_the_url_names_the_symbol_interval_and_one_day():
    assert chart_url("^GSPC", "15m") == (
        "https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC?interval=15m&range=1d"
    )


@pytest.mark.parametrize(
    ("symbol", "text"),
    [("^GSPC", "GSPC"), ("tsla", "TSLA"), ("VOD.L", "VOD.L"), ("GBPUSD=X", "GBPUSD=X"), ("^^X", "^X")],
)
def test_a_ticker_is_upper_case_without_one_leading_caret(symbol, text):
    assert ticker_text(symbol) == text


# --- a hostile or changed answer


def _series(data, times=None, closes=None):
    result = data["chart"]["result"][0]
    if times is not None:
        result["timestamp"] = times
    if closes is not None:
        result["indicators"]["quote"][0]["close"] = closes
    return data


@pytest.mark.parametrize("close", ["2", "x", True, [1], {"a": 1}, float("nan"), float("inf"), 1e308, -1e308, 1e12])
def test_a_close_that_is_not_a_sensible_number_is_left_out_of_the_series(close):
    data = _series(_load("tsla_15m.json"), times=[1, 2, 3], closes=[100.0, close, 101.0])
    assert parse_chart(data).points == [(1, 100.0), (3, 101.0)]


@pytest.mark.parametrize("when", ["2", None, True, float("nan"), 1e308])
def test_a_time_that_is_not_a_sensible_number_leaves_its_point_out(when):
    data = _series(_load("tsla_15m.json"), times=[1, when, 3], closes=[100.0, 100.5, 101.0])
    assert parse_chart(data).points == [(1, 100.0), (3, 101.0)]


def test_a_series_of_nothing_usable_is_refused():
    data = _series(_load("tsla_15m.json"), times=[1, 2], closes=["a", float("nan")])
    with pytest.raises(ValueError, match="close"):
        parse_chart(data)


def test_points_come_back_in_time_order_whatever_the_order_sent():
    data = _series(_load("tsla_15m.json"), times=[30, 10, 20], closes=[3.0, 1.0, 2.0])
    assert parse_chart(data).points == [(10, 1.0), (20, 2.0), (30, 3.0)]


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf"), 1e308, 1e12, "391.54"])
@pytest.mark.parametrize("key", ["regularMarketPrice", "chartPreviousClose"])
def test_a_price_that_is_not_a_sensible_number_is_refused(key, value):
    data = _load("tsla_15m.json")
    data["chart"]["result"][0]["meta"][key] = value
    with pytest.raises(ValueError, match=key):
        parse_chart(data)


def test_a_previous_close_that_is_not_above_zero_is_refused_so_the_change_keeps_its_sign():
    data = _load("tsla_15m.json")
    data["chart"]["result"][0]["meta"]["chartPreviousClose"] = -37.63
    with pytest.raises(ValueError, match="chartPreviousClose"):
        parse_chart(data)


def test_a_change_too_big_to_be_credible_is_refused():
    data = _load("tsla_15m.json")
    meta = data["chart"]["result"][0]["meta"]
    meta["chartPreviousClose"] = 1e-9
    with pytest.raises(ValueError, match="change"):
        parse_chart(data)


@pytest.mark.parametrize("symbol", [".", "..", "...", "^", "="])
def test_a_symbol_made_only_of_dots_or_marks_is_refused(symbol):
    with pytest.raises(ValueError):
        check_symbol(symbol)


@pytest.mark.parametrize("value", [10**400, -(10**400)], ids=["huge", "huge-negative"])
@pytest.mark.parametrize("key", ["regularMarketPrice", "chartPreviousClose"])
def test_an_integer_too_big_for_a_float_is_refused_and_not_an_overflow(key, value):
    data = _load("tsla_15m.json")
    data["chart"]["result"][0]["meta"][key] = value
    with pytest.raises(ValueError, match=key):
        parse_chart(data)


def test_a_time_or_close_too_big_for_a_float_is_left_out():
    data = _series(_load("tsla_15m.json"), times=[1, 10**400, 3], closes=[100.0, 100.5, 10**400])
    assert parse_chart(data).points == [(1, 100.0)]


@pytest.mark.parametrize(
    "bad",
    [float("nan"), float("inf"), 1e308, 10**400, True, "9", None],
    ids=["nan", "inf", "1e308", "huge", "bool", "text", "null"],
)
@pytest.mark.parametrize("key", ["start", "end"])
def test_a_session_time_that_is_not_a_sensible_number_falls_back_to_the_other_period(key, bad):
    data = _load("tsla_15m.json")
    meta = data["chart"]["result"][0]["meta"]
    current = meta["currentTradingPeriod"]["regular"]
    meta["tradingPeriods"][0][0][key] = bad
    assert parse_chart(data).session == (current["start"], current["end"])
