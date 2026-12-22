"""Yahoo's chart answer for one symbol: reading it, the change on the day, and symbol handling.

No board imports, so it is tested off the board. The answer is the decoded JSON of Yahoo's chart endpoint, at HOST,
path /v8/finance/chart/<symbol>, with the query interval=<i>&range=1d (see chart_url). The endpoint is unofficial, so
every field is checked and a missing one raises ValueError, never a KeyError or TypeError from deep inside an app.
"""

from collections import namedtuple

HOST = "query1.finance.yahoo.com"
UP = "up"
DOWN = "down"
FLAT = "flat"

_SYMBOL_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.^-=")
MAX_SYMBOL_LENGTH = 20
# The largest size of a value taken as a price or a time. Real prices and unix times are far below it; anything
# larger, or not finite, is a changed or hostile answer, and would overflow the graph's arithmetic.
MAX_VALUE = 1e12
# The largest change on the day, in percent, taken as credible: it keeps the text on the panel to ten characters.
MAX_CHANGE_PERCENT = 100000

# price, previous_close: the latest price and the previous day's close, in `currency` (London shares are in pence,
#   "GBp"). decimals: how many decimals Yahoo quotes the price with (priceHint), 2 for a share, 4 for a currency pair.
# points: a list of (unix time, close) for the day, minutes with no trade left out.
# session: (start, end) of the regular session the points belong to. This is the series' own day, which is the day
#   before today when the market has not yet opened.
# current: (start, end) of the regular session that is current or next, which tells whether the market is open now.
Quote = namedtuple("Quote", ["price", "previous_close", "currency", "decimals", "points", "session", "current"])


def _sensible(value):
    """True for an int or float whose absolute value is below MAX_VALUE.

    A bool, text, null, nan or infinity is not.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    # One comparison does it all: nan and the infinities fail it, and an integer too big for a float does not overflow.
    return -MAX_VALUE < value < MAX_VALUE


def _number(meta, key):
    """meta[key] as a number, or ValueError naming the key when it is missing, null or not a sensible number."""
    value = meta.get(key)
    if not _sensible(value):
        raise ValueError("the answer has no sensible %s" % key)
    return value


def _period(holder):
    """(start, end) from a dict with those keys, or None when either is missing or not a sensible number."""
    try:
        start, end = holder["start"], holder["end"]
    except (KeyError, TypeError):
        return None
    if _sensible(start) and _sensible(end):
        return (start, end)
    return None


def _points(result):
    """The (time, close) pairs of the series in time order. A pair with a time or a close that is null or not a
    sensible number is left out, so one bad minute does not spoil the day. An answer with no series gives []."""
    try:
        times = result["timestamp"]
        closes = result["indicators"]["quote"][0]["close"]
    except (KeyError, IndexError, TypeError):
        return []
    if not isinstance(times, list) or not isinstance(closes, list):
        return []
    points = [(when, close) for when, close in zip(times, closes) if _sensible(when) and _sensible(close)]
    points.sort()
    return points


def parse_chart(data, need_series=True):
    """Turn the decoded chart answer into a Quote.

    Raises ValueError, naming what is wrong, for an answer with no chart, no result (an unknown symbol answers with
    an error object, whose code and description are in the message) or no meta; a missing, null or not sensible price,
    previous close or currency; a previous close that is not above zero; a change on the day of 100000% or more; or no
    trading period. A series with no usable close is also refused, unless `need_series` is False: a caller that only
    wants the prices has no use for the series, and Yahoo sends none before the first trade of a session.
    """
    chart = data.get("chart") if isinstance(data, dict) else None
    if not isinstance(chart, dict):
        raise ValueError("the answer has no chart")  # noqa: TRY004 - callers catch ValueError
    results = chart.get("result")
    if not results:
        error = chart.get("error")
        if isinstance(error, dict):
            raise ValueError("%s: %s" % (error.get("code"), error.get("description")))
        raise ValueError("the answer has no result")
    result = results[0]
    meta = result.get("meta") if isinstance(result, dict) else None
    if not isinstance(meta, dict):
        raise ValueError("the answer has no meta")  # noqa: TRY004 - callers catch ValueError

    price = _number(meta, "regularMarketPrice")
    previous_close = _number(meta, "chartPreviousClose")
    if previous_close <= 0:
        # Zero cannot be divided by, and a negative one (oil futures once closed below zero) flips the change's sign.
        raise ValueError("chartPreviousClose is not above zero")
    if abs(price - previous_close) / previous_close * 100 >= MAX_CHANGE_PERCENT:
        raise ValueError("the change on the day is not credible")
    currency = meta.get("currency")
    if not isinstance(currency, str) or not currency:
        raise ValueError("the answer has no currency")
    hint = meta.get("priceHint")
    decimals = hint if isinstance(hint, int) and not isinstance(hint, bool) and 0 <= hint <= 8 else 2

    points = _points(result)
    if need_series and not points:
        raise ValueError("the series has no close")

    current = None
    try:
        current = _period(meta["currentTradingPeriod"]["regular"])
    except (KeyError, TypeError):
        pass
    session = None
    try:
        session = _period(meta["tradingPeriods"][0][0])
    except (KeyError, IndexError, TypeError):
        pass
    session = session or current or ((points[0][0], points[-1][0]) if points else None)
    if session is None:
        raise ValueError("the answer has no trading period")
    return Quote(price, previous_close, currency, decimals, points, session, current or session)


def change_percent(quote):
    """The signed change of the latest price on the previous close, as a percentage."""
    return (quote.price - quote.previous_close) / quote.previous_close * 100


def direction(quote, decimals):
    """UP, DOWN or FLAT. A change that shows as zero at `decimals` decimals is FLAT, so +0.004% is no green 0.00."""
    shown = round(change_percent(quote), decimals)
    if shown > 0:
        return UP
    if shown < 0:
        return DOWN
    return FLAT


def check_symbol(symbol):
    """Return `symbol` if it is a Yahoo symbol, else raise ValueError.

    A Yahoo symbol is one to 20 ASCII letters, digits and . ^ - =, with at least one letter or digit. It covers
    shares with an exchange suffix, indices, currency pairs, futures and crypto pairs.
    """
    if not isinstance(symbol, str) or not symbol or len(symbol) > MAX_SYMBOL_LENGTH:
        raise ValueError("Invalid stock symbol: %r" % (symbol,))
    # At least one letter or digit, so ".." can never become part of the URL's path. CircuitPython has no str.isalnum.
    if any(char not in _SYMBOL_CHARS for char in symbol) or all(char in ".^-=" for char in symbol):
        raise ValueError("Invalid stock symbol: %r" % (symbol,))
    return symbol


def encode_symbol(symbol):
    """`symbol` made safe for a URL path: ^ and = are the only characters a valid symbol has that are not."""
    return symbol.replace("^", "%5E").replace("=", "%3D")


def chart_url(symbol, interval):
    """The URL of the chart answer for `symbol` (already checked) over one day in steps of `interval`, e.g. "15m"."""
    return "https://%s/v8/finance/chart/%s?interval=%s&range=1d" % (HOST, encode_symbol(symbol), interval)


def ticker_text(symbol):
    """The ticker as shown: upper case, with one leading ^ taken off, so ^GSPC shows as GSPC."""
    text = symbol.upper()
    # A slice, not str.removeprefix, which not every CircuitPython build has.
    return text[1:] if text.startswith("^") else text  # noqa: FURB188
