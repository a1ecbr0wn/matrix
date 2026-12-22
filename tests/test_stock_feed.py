"""Tests for core.stock_feed: when a symbol is fetched, and what a good or bad answer does."""

import json
from pathlib import Path

import pytest

from matrix_apps.core.clock import datetime, timedelta, timezone
from matrix_apps.core.stock_feed import CLOSED_REFRESH, HEADERS, RETRY, UNKNOWN_RETRY, SymbolFeed
from matrix_apps.core.stock_quote import chart_url

FIXTURES = Path(__file__).parent / "fixtures" / "yahoo"
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
# The session that is current in tsla_15m.json: 14:30 to 21:00 UTC on 22 December 2026.
OPEN_START = 1797949800
OPEN_END = 1797973200
REFRESH = timedelta(minutes=5)


def at(unix):
    return EPOCH + timedelta(seconds=unix)


def _load(name):
    return json.loads((FIXTURES / name).read_text())


class FakeResponse:
    def __init__(self, status=200, data=None):
        self.status_code = status
        self._data = data
        self.closed = False

    def json(self):
        if isinstance(self._data, Exception):
            raise self._data
        return self._data

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, *outcomes):
        self._outcomes = list(outcomes)
        self.requests = []
        self.responses = []

    def get(self, url, **kwargs):
        self.requests.append((url, kwargs))
        outcome = self._outcomes.pop(0) if len(self._outcomes) > 1 else self._outcomes[0]
        if isinstance(outcome, Exception):
            raise outcome
        self.responses.append(outcome)
        return outcome


def _feed(symbol="TSLA", need_series=True):
    return SymbolFeed(symbol, "15m", REFRESH, need_series, "stock_chart_TSLA")


def _good():
    return FakeResponse(200, _load("tsla_15m.json"))


# --- fetching


def test_a_fetch_asks_for_the_symbols_chart_with_a_user_agent_and_keeps_the_quote():
    feed, session = _feed("^GSPC"), FakeSession(FakeResponse(200, _load("gspc_15m.json")))
    feed.fetch(at(OPEN_START), session)
    assert session.requests == [(chart_url("^GSPC", "15m"), {"headers": HEADERS})]
    assert "User-Agent" in HEADERS
    assert feed.quote.price == 7349.16
    assert not feed.unknown


def test_the_response_is_closed_after_a_good_answer_and_after_a_bad_one():
    feed = _feed()
    session = FakeSession(_good(), FakeResponse(500))
    feed.fetch(at(OPEN_START), session)
    feed.fetch(at(OPEN_START + 1000), session)
    assert all(response.closed for response in session.responses)


@pytest.mark.parametrize(
    "outcome",
    [
        OSError("no route"),
        FakeResponse(500),
        FakeResponse(200, ValueError("not json")),
        FakeResponse(200, {"chart": {}}),
    ],
)
def test_a_failed_fetch_never_raises_keeps_the_last_quote_and_is_reported_once(outcome, mocker):
    feed = _feed()
    feed.fetch(at(OPEN_START), FakeSession(_good()))
    before = feed.quote
    log = mocker.patch("matrix_apps.core.log.log")
    feed.fetch(at(OPEN_START + 1000), FakeSession(outcome))
    feed.fetch(at(OPEN_START + 2000), FakeSession(outcome))
    assert feed.quote is before
    log.assert_called_once()  # the same failure twice is one line
    assert not feed.due(at(OPEN_START + 2000) + timedelta(minutes=1))  # and the next try waits for the retry


def test_a_symbol_yahoo_does_not_know_is_marked_unknown():
    feed = _feed("NOSUCH")
    feed.fetch(at(OPEN_START), FakeSession(FakeResponse(404, _load("unknown_symbol.json"))))
    assert feed.unknown
    assert feed.quote is None


def test_a_good_answer_after_an_unknown_one_clears_it():
    feed = _feed()
    feed.fetch(at(OPEN_START), FakeSession(FakeResponse(404, None)))
    feed.fetch(at(OPEN_START + 3600), FakeSession(_good()))
    assert not feed.unknown
    assert feed.quote is not None


def test_a_feed_that_does_not_need_the_series_accepts_an_answer_with_none():
    data = _load("tsla_15m.json")
    del data["chart"]["result"][0]["timestamp"]
    feed = SymbolFeed("TSLA", "1d", REFRESH, False, "stock_list_TSLA")
    feed.fetch(at(OPEN_START), FakeSession(FakeResponse(200, data)))
    assert feed.quote.points == []


def test_a_symbol_that_is_not_one_is_refused_when_the_feed_is_made():
    with pytest.raises(ValueError):
        SymbolFeed("A B", "15m", REFRESH, True, "x")


# --- when a fetch is due


def test_a_feed_that_has_never_fetched_is_due():
    assert _feed().due(at(OPEN_START))


def test_while_the_market_is_open_it_is_due_after_the_refresh_interval():
    feed = _feed()
    feed.fetch(at(OPEN_START + 100), FakeSession(_good()))
    assert not feed.due(at(OPEN_START + 100 + 299))
    assert feed.due(at(OPEN_START + 100 + 300))


def test_when_the_market_is_closed_it_is_due_after_the_closed_interval():
    feed = _feed()
    closed = OPEN_END + 100
    feed.fetch(at(closed), FakeSession(_good()))
    assert not feed.due(at(closed + int(CLOSED_REFRESH.total_seconds()) - 1))
    assert feed.due(at(closed + int(CLOSED_REFRESH.total_seconds())))


def test_a_session_that_has_started_since_the_last_fetch_makes_it_due_at_once():
    feed = _feed()
    before_open = OPEN_START - 1000
    feed.fetch(at(before_open), FakeSession(_good()))
    assert not feed.due(at(OPEN_START - 1))  # still closed, and well inside the closed interval
    assert feed.due(at(OPEN_START))


def test_the_market_closing_does_not_make_it_due():
    feed = _feed()
    feed.fetch(at(OPEN_END - 100), FakeSession(_good()))
    assert not feed.due(at(OPEN_END + 10))


def test_after_a_failure_it_is_due_after_the_retry_wait_and_not_before():
    feed = _feed()
    feed.fetch(at(OPEN_START), FakeSession(FakeResponse(500)))
    assert not feed.due(at(OPEN_START) + RETRY - timedelta(seconds=1))
    assert feed.due(at(OPEN_START) + RETRY)


def test_after_a_failure_the_retry_wait_counts_from_the_attempt_even_with_an_old_quote():
    feed = _feed()
    feed.fetch(at(OPEN_START), FakeSession(_good()))
    later = at(OPEN_START + 10_000)
    feed.fetch(later, FakeSession(OSError("down")))
    assert not feed.due(later + timedelta(minutes=1))
    assert feed.due(later + RETRY)


def test_an_unknown_symbol_is_tried_again_after_the_longer_wait():
    feed = _feed("NOSUCH")
    feed.fetch(at(OPEN_START), FakeSession(FakeResponse(404, None)))
    assert not feed.due(at(OPEN_START) + RETRY)
    assert feed.due(at(OPEN_START) + UNKNOWN_RETRY)


def test_the_waits_are_what_the_spec_says():
    assert CLOSED_REFRESH == timedelta(hours=1)
    assert RETRY == timedelta(minutes=5)
    assert UNKNOWN_RETRY == timedelta(hours=1)


def test_a_runtime_error_from_the_socket_layer_is_a_failure_like_any_other():
    feed = _feed()
    feed.fetch(at(OPEN_START), FakeSession(RuntimeError("no data from socket")))
    assert feed.quote is None
    assert not feed.due(at(OPEN_START) + timedelta(minutes=4))
    assert feed.due(at(OPEN_START) + timedelta(minutes=5))
