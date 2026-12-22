from ..core.clock import timedelta
from ..core.draw_commands import AppFrame, Grid
from ..core.layout import BOTTOM_Y, ICON_AREA_X, MATRIX_WIDTH
from ..core.log import FetchReport
from ..core.marquee import NoDataMarquee
from ..core.stock_chart import chart_colors, chart_direction, chart_rows
from ..core.stock_display import change_text, chart_header, direction_color, price_text
from ..core.stock_feed import SymbolFeed
from ..core.stock_quote import check_symbol, direction, ticker_text
from .base import App

REFRESH_INTERVAL = timedelta(minutes=5)
NO_DATA_TEXT = "NO STOCK DATA"
SHOW = ("price", "change")
# The graph is 15 rows high, in the 16 pixel bottom strip, leaving a pixel at the panel's bottom edge.
CHART_HEIGHT = 15
# 15 minute steps are about 27 points and under 4 KB for a US share's day: plenty for 64 columns.
INTERVAL = "15m"
# What building a frame from a quote could raise, whatever the quote held.
_FRAME_ERRORS = (ValueError, TypeError, OverflowError, ZeroDivisionError, KeyError, IndexError, MemoryError)


class StockChartApp(App):
    """One symbol's day on the panel: its ticker with the price or the change beneath it in the top right, and the
    day's graph across the bottom half. The local clock stays top-left.

    The data is Yahoo's public chart endpoint (no key; see core.stock_quote), fetched every 5 minutes while the
    symbol's market is open and hourly while it is closed, and retried after 5 minutes on a failure (hourly for a
    symbol Yahoo does not know). The graph is the most recent trading day, so outside market hours it shows the last
    session.
    """

    dot_color = "#3cff5a"

    def __init__(self, symbol, label=None, show="price"):
        """symbol is a Yahoo symbol (see core.stock_quote.check_symbol); label, when given, is the text shown for it
        instead of the ticker; show is "price" or "change", the line beneath the ticker.

        Raises ValueError for any of them being invalid, so a config mistake stops the program at startup.
        """
        check_symbol(symbol)
        if label is not None and (not isinstance(label, str) or not label):
            raise ValueError("Invalid stock_chart label: %r" % (label,))
        if show not in SHOW:
            raise ValueError("stock_chart show must be one of %s, not %r" % (", ".join(SHOW), show))
        self.name = "stock_chart_%s" % ticker_text(symbol)
        self.label = label or ticker_text(symbol)
        self.show = show
        self._feed = SymbolFeed(symbol, INTERVAL, REFRESH_INTERVAL, True, self.name)
        self._graph = None  # (quote, rows) of the last graph drawn: the quote changes only on a fetch
        self._no_data = NoDataMarquee(NO_DATA_TEXT)
        self._report = FetchReport(self.name)
        self.scroll_rows = (self._no_data.row,)

    def update(self, now, session):
        """Fetch the symbol when it is due (see core.stock_feed.SymbolFeed). A failure keeps the last quote."""
        if session is None:
            return
        if self._feed.due(now):
            self._feed.fetch(now, session)

    def _rows(self, quote):
        """The graph's layer rows, worked out again only when the quote is a new one."""
        if self._graph is None or self._graph[0] is not quote:
            self._graph = (quote, chart_rows(quote, MATRIX_WIDTH, CHART_HEIGHT))
        return self._graph[1]

    def render(self, now):
        """The no-data marquee until a fetch succeeds, then the ticker, the second line and the graph.

        The ticker and the second line are drawn in the icon area's place but as rows, because a frame's icon is a
        single command and this needs two lines. The compositor draws the clock, since the frame is not fullscreen.
        """
        quote = self._feed.quote
        if quote is None:
            return self._no_data.render()
        try:
            second = price_text(quote) if self.show == "price" else change_text(quote, 2)
            header = chart_header(self.label, second, direction_color(direction(quote, 2)), offset_x=ICON_AREA_X)
            grid = Grid(x=0, y=BOTTOM_Y, rows=self._rows(quote), colors=chart_colors(chart_direction(quote)))
        except _FRAME_ERRORS as error:
            # Nothing a render raises may reach the main loop, which would stop the board. The quote was checked when it
            # was read, so this is a safety net: say so once and show the no-data message.
            self._report.report_error(error)
            return self._no_data.render()
        return AppFrame(icon=None, rows=header + [grid])
