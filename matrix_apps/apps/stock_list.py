from ..core.clock import timedelta
from ..core.draw_commands import AppFrame
from ..core.log import FetchReport, log
from ..core.marquee import NoDataMarquee
from ..core.pixel_icons import centered_icon
from ..core.stock_chart import FLAT_COLOR
from ..core.stock_display import COUNTS, NO_VALUE, change_text, direction_color, list_texts
from ..core.stock_feed import SymbolFeed
from ..core.stock_quote import check_symbol, direction, ticker_text
from .base import App

REFRESH_INTERVAL = timedelta(minutes=2)
NO_DATA_TEXT = "NO STOCK DATA"
NO_QUOTE = NO_VALUE
MODES = ("strip", "full")
# One day in one step is all the list needs: the prices are in the answer's meta, and the answer is about 1.3 KB.
INTERVAL = "1d"
# The chart icons have colours of their own, so the tint is not used. Three small rows are cramped, so they get the
# smaller icon.
ICON_TINT = FLAT_COLOR
ICON = "chart"
ICON_SMALL = "chart_small"
CHANGE_DECIMALS = 1
# What building a frame from the quotes could raise, whatever they held.
_FRAME_ERRORS = (ValueError, TypeError, OverflowError, ZeroDivisionError, KeyError, IndexError, MemoryError)


def _entry(item):
    """(symbol, label) for one `symbols` item: a symbol as text, or an object with a "symbol" and an optional "label".

    Raises ValueError for anything else, a symbol Yahoo could not have, or a label that is not text.
    """
    if isinstance(item, dict):
        symbol, label = item.get("symbol"), item.get("label")
    else:
        symbol, label = item, None
    check_symbol(symbol)
    if label is not None and (not isinstance(label, str) or not label):
        raise ValueError("Invalid stock_list label: %r" % (label,))
    return symbol, label or ticker_text(symbol)


class StockListApp(App):
    """Several symbols as a list, each as its ticker on the left and its change on the day on the right, in green or
    red.

    In "strip" mode the clock and a chart icon stay up, and the bottom half shows two symbols in the large font or
    three in the small font. In "full" mode the list takes the whole panel with two to four symbols in the large font.
    The data is Yahoo's public chart endpoint (no key; see core.stock_quote), one request per symbol, one symbol per
    pass of the main loop. Each symbol is fetched every 2 minutes while its market is open and hourly while it is
    closed.
    """

    dot_color = "#3cff5a"

    def __init__(self, symbols, mode="strip"):
        """symbols is a list of symbols or {"symbol": ..., "label": ...} objects (see _entry); mode is "strip" or
        "full". The mode's range of counts is in core.stock_display.COUNTS. More symbols than the range allows are cut
        to the first ones that fit, with a warning logged naming the ones dropped, so a long list still works; the
        symbols that are cut are not checked.

        Raises ValueError for a mode, a symbols value that is not a list or tuple, fewer symbols than the range needs,
        or any invalid symbol or label among those kept, so a config mistake stops the program at startup.
        """
        if mode not in MODES:
            raise ValueError("stock_list mode must be one of %s, not %r" % (", ".join(MODES), mode))
        if not isinstance(symbols, (list, tuple)):
            raise ValueError("stock_list symbols must be a list")  # noqa: TRY004 - callers catch ValueError
        low, high = COUNTS[mode]
        if len(symbols) < low:
            raise ValueError("stock_list %s mode needs %d to %d symbols, not %d" % (mode, low, high, len(symbols)))
        if len(symbols) > high:
            dropped = ", ".join(str(item) for item in symbols[high:])
            log(
                "stock_list: %d symbols given but %s mode shows %d, not shown: %s" % (len(symbols), mode, high, dropped)
            )
            symbols = symbols[:high]
        entries = [_entry(item) for item in symbols]
        self.mode = mode
        self.name = "stock_list_%s" % "_".join(ticker_text(symbol) for symbol, _label in entries)
        self._labels = [label for _symbol, label in entries]
        self._feeds = [
            SymbolFeed(symbol, INTERVAL, REFRESH_INTERVAL, False, "stock_list_%s" % ticker_text(symbol))
            for symbol, _label in entries
        ]
        self._no_data = NoDataMarquee(NO_DATA_TEXT)
        self._report = FetchReport(self.name)
        self.scroll_rows = (self._no_data.row,)

    def update(self, now, session):
        """Fetch the first symbol that is due, and only that one, so a pass waits for one request and not several."""
        if session is None:
            return
        for feed in self._feeds:
            if feed.due(now):
                feed.fetch(now, session)
                return

    def _icon(self):
        """The chart icon for the icon area: none in "full" mode, which has no icon area, the small one for three
        symbols and the full-size one for two."""
        if self.mode != "strip":
            return None
        return centered_icon(ICON_SMALL if len(self._feeds) == 3 else ICON, ICON_TINT)

    def render(self, now):
        """The no-data marquee until a symbol has a quote, then the list.

        A symbol with no quote shows two dashes in grey, so one that Yahoo does not know does not hide the others.
        """
        if all(feed.quote is None for feed in self._feeds):
            return self._no_data.render(icon=self._icon())
        try:
            texts = list_texts(self._rows(), self.mode)
        except _FRAME_ERRORS as error:
            # Nothing a render raises may reach the main loop, which would stop the board. The quotes were checked when
            # they were read, so this is a safety net: say so once and show the no-data message.
            self._report.report_error(error)
            return self._no_data.render(icon=self._icon())
        if self.mode == "full":
            return AppFrame(icon=None, rows=texts, fullscreen=True)
        return AppFrame(icon=self._icon(), rows=texts)

    def _rows(self):
        """A (label, value, colour) for each symbol: its change in the direction's colour, or two dashes in grey."""
        rows = []
        # An index and not zip(strict=True), which CircuitPython's zip does not take.
        for index, feed in enumerate(self._feeds):
            label, quote = self._labels[index], feed.quote
            if quote is None:
                rows.append((label, NO_QUOTE, FLAT_COLOR))
            else:
                rows.append(
                    (label, change_text(quote, CHANGE_DECIMALS), direction_color(direction(quote, CHANGE_DECIMALS)))
                )
        return rows
