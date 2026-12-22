"""Tests for the stock_chart and stock_list apps."""

import json
from pathlib import Path

import pytest

from matrix_apps.apps.stock_chart import StockChartApp
from matrix_apps.apps.stock_list import StockListApp
from matrix_apps.core.clock import datetime, timedelta, timezone
from matrix_apps.core.draw_commands import Grid, Text
from matrix_apps.core.layout import BOTTOM_Y, ICON_AREA_X
from matrix_apps.core.stock_chart import DOWN_COLOR, FLAT_COLOR, UP_COLOR
from matrix_apps.core.stock_quote import chart_url

FIXTURES = Path(__file__).parent / "fixtures" / "yahoo"
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
OPEN_START = 1797949800  # 14:30 UTC on 22 December 2026, the open in the fixtures


def at(unix):
    return EPOCH + timedelta(seconds=unix)


NOW = at(OPEN_START + 100)


def _load(name):
    return json.loads((FIXTURES / name).read_text())


class FakeResponse:
    def __init__(self, status=200, data=None):
        self.status_code = status
        self._data = data

    def json(self):
        return self._data

    def close(self):
        pass


class FakeSession:
    """Answers each URL from a dict of url to response (or exception); anything else is a 404."""

    def __init__(self, answers):
        self.answers = answers
        self.requests = []

    def get(self, url, **kwargs):
        self.requests.append(url)
        answer = self.answers.get(url, FakeResponse(404, None))
        if isinstance(answer, Exception):
            raise answer
        return answer


def _answers():
    return {
        chart_url("TSLA", "15m"): FakeResponse(200, _load("tsla_15m.json")),
        chart_url("TSLA", "1d"): FakeResponse(200, _load("tsla_1d.json")),
        chart_url("^GSPC", "1d"): FakeResponse(200, _load("gspc_15m.json")),
        chart_url("VOD.L", "1d"): FakeResponse(200, _load("vod_l_15m.json")),
        chart_url("GBPUSD=X", "1d"): FakeResponse(200, _load("gbpusd_15m.json")),
    }


def _texts(frame):
    return [command for command in frame.rows if isinstance(command, Text)]


# --- stock_chart


def test_the_chart_app_shows_a_no_data_message_until_it_has_a_quote():
    app = StockChartApp("TSLA")
    frame = app.render(NOW)
    assert frame.icon is None
    assert len(frame.rows) == 1
    assert app.scroll_rows


def test_an_app_with_no_session_fetches_nothing():
    app = StockChartApp("TSLA")
    app.update(NOW, None)
    assert app.render(NOW).rows[0].text == "NO STOCK DATA"


def test_the_chart_frame_has_the_ticker_the_price_and_the_graph():
    app = StockChartApp("TSLA")
    session = FakeSession(_answers())
    app.update(NOW, session)
    assert session.requests == [chart_url("TSLA", "15m")]
    frame = app.render(NOW)
    assert not frame.fullscreen
    assert frame.icon is None
    ticker, second = _texts(frame)
    assert (ticker.text, ticker.size, ticker.color) == ("TSLA", "large", "#ffffff")
    assert second.text == "391.54"
    assert second.color == DOWN_COLOR  # 391.54 is below the previous close of 393.33
    assert ticker.x >= ICON_AREA_X and second.x >= ICON_AREA_X  # drawn in the icon area, in panel coordinates
    (grid,) = [command for command in frame.rows if isinstance(command, Grid)]
    assert (grid.x, grid.y) == (0, BOTTOM_Y)
    assert len(grid.rows) == 15
    assert grid.colors[1] == DOWN_COLOR


def test_the_chart_app_can_show_the_change_instead_of_the_price():
    app = StockChartApp("TSLA", show="change")
    app.update(NOW, FakeSession(_answers()))
    _ticker, second = _texts(app.render(NOW))
    assert second.text == "-0.46%"


def test_the_chart_app_uses_its_label_for_the_ticker():
    app = StockChartApp("^GSPC", label="SP500")
    assert _ticker_text(app) == "SP500"


def test_the_chart_app_shows_a_symbols_ticker_without_its_caret():
    app = StockChartApp("^GSPC")
    app.update(NOW, FakeSession({chart_url("^GSPC", "15m"): FakeResponse(200, _load("gspc_15m.json"))}))
    assert _ticker_text(app) == "GSPC"
    assert app.render(NOW).rows[1].color == UP_COLOR


def _ticker_text(app):
    app.update(
        NOW,
        FakeSession(
            {
                chart_url("^GSPC", "15m"): FakeResponse(200, _load("gspc_15m.json")),
            }
        ),
    )
    return _texts(app.render(NOW))[0].text


def test_the_chart_app_keeps_the_last_quote_when_a_fetch_fails():
    app = StockChartApp("TSLA")
    app.update(NOW, FakeSession(_answers()))
    later = NOW + timedelta(hours=2)
    app.update(later, FakeSession({chart_url("TSLA", "15m"): OSError("down")}))
    assert _texts(app.render(later))[1].text == "391.54"


def test_the_chart_app_fetches_again_after_the_refresh_interval_and_not_before():
    app = StockChartApp("TSLA")
    session = FakeSession(_answers())
    app.update(NOW, session)
    app.update(NOW + timedelta(minutes=4), session)
    assert len(session.requests) == 1
    app.update(NOW + timedelta(minutes=5), session)
    assert len(session.requests) == 2


def test_the_chart_graph_is_computed_once_per_quote_not_once_per_frame():
    app = StockChartApp("TSLA")
    app.update(NOW, FakeSession(_answers()))
    first = app.render(NOW).rows[-1].rows
    assert app.render(NOW).rows[-1].rows is first


def test_a_frame_that_cannot_be_built_is_the_no_data_message_and_never_an_exception(mocker):
    app = StockChartApp("TSLA")
    app.update(NOW, FakeSession(_answers()))
    mocker.patch("matrix_apps.apps.stock_chart.chart_rows", side_effect=ValueError("bad"))
    log = mocker.patch("matrix_apps.core.log.log")
    for _ in range(3):
        frame = app.render(NOW)
        assert frame.rows[0].text == "NO STOCK DATA"
    log.assert_called_once()  # reported once, not on every frame


@pytest.mark.parametrize("symbol", ["", None, "A B", "TS/LA", 5])
def test_the_chart_app_refuses_a_bad_symbol(symbol):
    with pytest.raises(ValueError):
        StockChartApp(symbol)


@pytest.mark.parametrize("show", ["both", "", None, "PRICE"])
def test_the_chart_app_refuses_an_unknown_show(show):
    with pytest.raises(ValueError):
        StockChartApp("TSLA", show=show)


@pytest.mark.parametrize("label", ["", 5, ["x"]])
def test_the_chart_app_refuses_a_bad_label(label):
    with pytest.raises(ValueError):
        StockChartApp("TSLA", label=label)


# --- stock_list


SYMBOLS = ["TSLA", "^GSPC", "VOD.L"]


def test_the_list_app_shows_a_no_data_message_until_a_symbol_has_a_quote():
    app = StockListApp(SYMBOLS[:2])
    frame = app.render(NOW)
    assert len(frame.rows) == 1
    assert app.scroll_rows


def test_the_list_app_fetches_one_symbol_per_pass():
    app = StockListApp(SYMBOLS)
    session = FakeSession(_answers())
    app.update(NOW, session)
    assert session.requests == [chart_url("TSLA", "1d")]
    app.update(NOW, session)
    assert session.requests == [chart_url("TSLA", "1d"), chart_url("^GSPC", "1d")]
    app.update(NOW, session)
    app.update(NOW, session)  # nothing more is due
    assert len(session.requests) == 3


def _filled(app):
    session = FakeSession(_answers())
    for _ in range(len(app._feeds)):
        app.update(NOW, session)
    return app


def test_strip_mode_keeps_the_clock_and_shows_the_chart_icon_over_three_small_rows():
    frame = _filled(StockListApp(SYMBOLS, "strip")).render(NOW)
    assert not frame.fullscreen
    assert frame.icon.name == "chart_small"  # three small rows are cramped, so the icon is the small one
    texts = _texts(frame)
    assert [text.text for text in texts[::2]] == ["TSLA", "GSPC", "VOD.L"]
    assert [text.text for text in texts[1::2]] == ["-0.5%", "+0.7%", "+1.6%"]
    assert {text.size for text in texts} == {"small"}


def test_each_row_is_coloured_by_its_direction():
    texts = _texts(_filled(StockListApp(SYMBOLS, "strip")).render(NOW))
    assert [text.color for text in texts[::2]] == [DOWN_COLOR, UP_COLOR, UP_COLOR]


def test_two_symbols_in_the_strip_are_large_beside_the_full_size_chart_icon():
    frame = _filled(StockListApp(SYMBOLS[:2], "strip")).render(NOW)
    assert {text.size for text in _texts(frame)} == {"large"}
    assert frame.icon.name == "chart"


def test_the_no_data_message_keeps_the_icon_that_the_list_will_have():
    assert StockListApp(SYMBOLS[:2], "strip").render(NOW).icon.name == "chart"
    assert StockListApp(SYMBOLS, "strip").render(NOW).icon.name == "chart_small"
    assert StockListApp(SYMBOLS, "full").render(NOW).icon is None


def test_the_default_mode_is_strip():
    assert not _filled(StockListApp(SYMBOLS[:2])).render(NOW).fullscreen


def test_full_mode_takes_the_whole_panel_with_no_icon():
    app = _filled(StockListApp(["TSLA", "^GSPC", "VOD.L", "GBPUSD=X"], "full"))
    frame = app.render(NOW)
    assert frame.fullscreen
    assert frame.icon is None
    assert [text.y for text in _texts(frame)[::2]] == [0, 8, 16, 24]


def test_a_label_replaces_the_ticker():
    app = _filled(StockListApp([{"symbol": "^GSPC", "label": "SP500"}, "TSLA"], "full"))
    assert _texts(app.render(NOW))[0].text == "SP500"


def test_a_symbol_with_no_quote_shows_two_dashes_in_grey_while_the_others_show_theirs():
    app = StockListApp(["TSLA", "NOSUCH"], "full")
    session = FakeSession(_answers())
    app.update(NOW, session)
    app.update(NOW, session)
    texts = _texts(app.render(NOW))
    assert [text.text for text in texts] == ["TSLA", "-0.5%", "NOSUCH", "--"]
    assert texts[3].color == FLAT_COLOR


def test_a_failed_fetch_of_one_symbol_does_not_stop_the_next():
    app = StockListApp(["TSLA", "^GSPC"], "full")
    answers = _answers()
    answers[chart_url("TSLA", "1d")] = OSError("down")
    session = FakeSession(answers)
    app.update(NOW, session)
    app.update(NOW, session)
    texts = _texts(app.render(NOW))
    assert texts[1].text == "--"
    assert texts[3].text == "+0.7%"


def test_a_list_that_cannot_be_laid_out_is_the_no_data_message_and_never_an_exception(mocker):
    app = _filled(StockListApp(SYMBOLS, "strip"))
    mocker.patch("matrix_apps.apps.stock_list.list_texts", side_effect=ValueError("bad"))
    log = mocker.patch("matrix_apps.core.log.log")
    for _ in range(3):
        assert app.render(NOW).rows[0].text == "NO STOCK DATA"
    log.assert_called_once()


@pytest.mark.parametrize(
    ("symbols", "mode"),
    [
        (["TSLA"], "strip"),
        ([], "strip"),
        (["A"], "full"),
        (["A", "B"], "wide"),
        (["A", "B"], None),
        ("TSLA", "strip"),
        (None, "strip"),
        (["A", 5], "strip"),
        (["A", ""], "strip"),
        (["A", "B C"], "strip"),
        (["A", {"label": "X"}], "strip"),
        (["A", {"symbol": "B", "label": ""}], "strip"),
        (["A", {"symbol": "B", "label": 5}], "strip"),
    ],
)
def test_the_list_app_refuses_a_bad_entry(symbols, mode):
    with pytest.raises(ValueError):
        StockListApp(symbols, mode)


@pytest.mark.parametrize(
    ("mode", "kept"),
    [("strip", ["A", "B", "C"]), ("full", ["A", "B", "C", "D"])],
)
def test_too_many_symbols_are_cut_to_the_modes_limit_and_the_cut_is_logged(mode, kept, mocker):
    log = mocker.patch("matrix_apps.apps.stock_list.log")
    app = StockListApp(["A", "B", "C", "D", "E", "F"], mode)
    assert [feed.symbol for feed in app._feeds] == kept
    assert app.name == "stock_list_%s" % "_".join(kept)
    (message,) = [call.args[0] for call in log.call_args_list]
    assert "6" in message and str(len(kept)) in message and mode in message
    assert "E" in message and "F" in message  # what was dropped, so the mistake can be found


@pytest.mark.parametrize(("mode", "symbols"), [("strip", ["A", "B", "C"]), ("full", ["A", "B", "C", "D"])])
def test_a_list_at_the_limit_is_not_cut_and_logs_nothing(mode, symbols, mocker):
    log = mocker.patch("matrix_apps.apps.stock_list.log")
    assert len(StockListApp(symbols, mode)._feeds) == len(symbols)
    log.assert_not_called()


def test_a_bad_symbol_among_the_ones_cut_is_not_reported():
    # Only the symbols that are kept are checked, the rest are dropped unread.
    assert len(StockListApp(["A", "B", "C", "not a symbol"], "strip")._feeds) == 3


def test_a_bad_symbol_among_the_ones_kept_is_still_refused():
    with pytest.raises(ValueError):
        StockListApp(["A", "not a symbol", "C", "D"], "strip")


def test_running_out_of_memory_while_drawing_is_the_no_data_message(mocker):
    chart = StockChartApp("TSLA")
    chart.update(NOW, FakeSession(_answers()))
    listing = _filled(StockListApp(SYMBOLS, "strip"))
    mocker.patch("matrix_apps.apps.stock_chart.chart_rows", side_effect=MemoryError)
    mocker.patch("matrix_apps.apps.stock_list.list_texts", side_effect=MemoryError)
    assert chart.render(NOW).rows[0].text == "NO STOCK DATA"
    assert listing.render(NOW).rows[0].text == "NO STOCK DATA"
