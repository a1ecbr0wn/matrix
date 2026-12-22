"""One symbol's data: when it is fetched, and what a good or a bad answer does to it.

An app holds one SymbolFeed per symbol, and fetches only the first that is due on each pass of the main loop, so a
pass waits for one request and never a burst.
"""

from .clock import datetime, timedelta, timezone
from .log import FetchReport
from .stock_quote import chart_url, check_symbol, parse_chart

# Yahoo refuses a request with no User-Agent (429), and accepts a generic one.
HEADERS = {"User-Agent": "matrix-display"}
# How soon a symbol is fetched again when its market is closed, after a failure, and when Yahoo does not know it.
CLOSED_REFRESH = timedelta(hours=1)
RETRY = timedelta(minutes=5)
UNKNOWN_RETRY = timedelta(hours=1)

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
# Failures an answer or a connection can cause. Anything else is a bug and is not hidden.
_FETCH_ERRORS = (OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError, MemoryError)


def _unix(now):
    """`now`, an aware UTC datetime, as unix seconds. Worked out from days and seconds, which every datetime
    implementation has, and not from total_seconds()."""
    delta = now - _EPOCH
    return delta.days * 86400 + delta.seconds


class SymbolFeed:
    """The latest Quote of one symbol, with the rules for fetching it.

    `quote` is None until a fetch succeeds, and stays the last good one after a failure. `unknown` is True after
    Yahoo answered 404 for the symbol. The refresh interval applies while the symbol's market is in its regular
    session, and CLOSED_REFRESH applies otherwise. A fetch is also due as soon as a session has started since the
    last success, so the open is not missed by up to an hour.
    """

    def __init__(self, symbol, interval, refresh, need_series, name):
        """`symbol` is checked (ValueError if it is not a Yahoo symbol). `interval` is the step of the series, such as
        "15m" or "1d"; `refresh` is a timedelta; `need_series` is False when only the prices are used; `name` is what
        the log calls the symbol.
        """
        self.symbol = check_symbol(symbol)
        self.quote = None
        self.unknown = False
        self._interval = interval
        self._refresh = refresh
        self._need_series = need_series
        self._report = FetchReport(name)
        self._failed = False
        self._last_attempt = None
        self._last_success = None
        self._success_unix = None

    def due(self, now):
        """Whether to fetch now: never fetched, a session started since the last success, or the refresh interval
        (open) or CLOSED_REFRESH (closed) is up since the last success. After a failure it is RETRY since the last
        attempt, or UNKNOWN_RETRY for a symbol Yahoo does not know.
        """
        if self._failed:
            wait = UNKNOWN_RETRY if self.unknown else RETRY
            return now - self._last_attempt >= wait
        if self._last_success is None:
            return True
        start, end = self.quote.current
        moment = _unix(now)
        if self._success_unix < start <= moment:
            return True
        wait = self._refresh if start <= moment < end else CLOSED_REFRESH
        return now - self._last_success >= wait

    def fetch(self, now, session):
        """Fetch the symbol's chart and store its Quote. A failed request or bad answer (see _FETCH_ERRORS) is logged
        once per change and the last quote is kept; any other exception propagates.
        """
        self._last_attempt = now
        try:
            response = session.get(chart_url(self.symbol, self._interval), headers=HEADERS)
            try:
                status = response.status_code
                data = response.json() if status == 200 else None
            finally:
                response.close()
            if status != 200:
                self._failed = True
                self.unknown = status == 404
                self._report.report("HTTP %d" % status)
                return
            self.quote = parse_chart(data, self._need_series)
            self.unknown = False
            self._failed = False
            self._last_success = now
            self._success_unix = _unix(now)
            self._report.report("ok")
        except _FETCH_ERRORS as error:
            self._failed = True
            self._report.report_error(error)
