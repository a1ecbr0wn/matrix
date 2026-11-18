from ..core.clock import timedelta
from ..core.contributions import ContributionParser, DAYS
from ..core.draw_commands import AppFrame, Grid
from ..core.layout import BOTTOM_HEIGHT, BOTTOM_Y, MATRIX_HEIGHT
from ..core.log import FetchReport
from ..core.marquee import NoDataMarquee
from ..core.pixel_icons import centered_icon
from .base import App

# Near-white, as in the GitHub mark; the icon has a single layer, so this tints all of it.
ICON_COLOR = "#e6edf3"

REFRESH_INTERVAL = timedelta(hours=1)
RETRY_INTERVAL = timedelta(minutes=5)
NO_DATA_TEXT = "NO GITHUB DATA"
CHUNK_SIZE = 1024

# Each mode is (weeks shown, pixels per day). The newest weeks are shown, 7 days tall. The strip's grid
# fits the 16 pixel bottom strip under the clock; the full mode's is too tall for it, so it takes the panel.
MODES = {"strip": (32, 2), "full": (16, 4)}

# Layer 0 is not drawn (a day outside the year); layers 1-5 are contribution levels 0-4. Each green is
# about 2.5 times the one before, because an LED panel's brightness is judged on a steep curve and an even
# ramp reads as one washed-out green. The panel is driven at 6 bits a channel, so these greens are levels
# 1, 4, 11, 27 and 63 of 63: no contributions is barely lit and the most is full brightness.
# The red channel stays at zero so the greens do not drift towards white.
SHADES = [None, "#000401", "#001005", "#002c0d", "#006e1e", "#00ff4a"]

_USERNAME_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-")


def _scaled(levels, weeks, size):
    """The newest `weeks` columns of the 7 level rows, each day drawn as a size by size block.

    Returns 7 * size strings of weeks * size layer digits.
    """
    rows = []
    for row in levels:
        line = "".join(digit * size for digit in row[-weeks:])
        rows.extend([line] * size)
    return rows


class GithubGridApp(App):
    """A GitHub user's contribution grid, as on the desktop view of their profile page.

    In "strip" mode the clock and a GitHub icon stay up and the grid fills the bottom strip; in "full" mode
    the grid takes the whole panel. The data is the public contributions page, so it needs no token; it is
    fetched hourly (see REFRESH_INTERVAL), and after a failure again after RETRY_INTERVAL.
    """

    dot_color = "#3cff5a"

    def __init__(self, username, mode="strip"):
        """username is a GitHub login (ASCII letters, digits and hyphens); mode is a key of MODES.

        Raises ValueError for either being invalid, so a config mistake stops the program at startup.
        """
        if not isinstance(username, str) or not username or any(char not in _USERNAME_CHARS for char in username):
            raise ValueError("Invalid GitHub username: %r" % (username,))
        if mode not in MODES:
            raise ValueError("Unknown github_grid mode: %r" % (mode,))
        self.name = "github_grid_%s" % username
        self.username = username
        self.mode = mode
        self._grid_rows = None
        self._last_success = None
        self._last_attempt = None
        self._report = FetchReport(self.name)
        self._no_data = NoDataMarquee(NO_DATA_TEXT)
        self.scroll_rows = (self._no_data.row,)

    def update(self, now, session):
        """Fetch the contributions page once the last good one is an hour old, at most once per RETRY_INTERVAL.

        The page is parsed as it streams in. Anything that goes wrong keeps the previous grid.
        """
        if session is None:
            return
        if self._last_success is not None and now - self._last_success < REFRESH_INTERVAL:
            return
        if self._last_attempt is not None and now - self._last_attempt < RETRY_INTERVAL:
            return
        self._last_attempt = now
        try:
            response = session.get("https://github.com/users/%s/contributions" % self.username)
            try:
                if response.status_code != 200:
                    self._report.report("HTTP %d" % response.status_code)
                    return
                parser = ContributionParser()
                for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                    parser.feed(chunk)
                levels = parser.rows()
            finally:
                response.close()
            weeks, size = MODES[self.mode]
            self._grid_rows = _scaled(levels, weeks, size)
            self._last_success = now
            self._report.report("ok")
        except (OSError, ValueError, KeyError, IndexError, TypeError, MemoryError) as error:
            # A network or page hiccup: keep the last grid (or the "no data" marquee) and retry later.
            self._report.report_error(error)

    def render(self, now):
        """Return this app's frame: the no-data marquee until a fetch succeeds, then the grid.

        In "strip" mode the GitHub icon stays up beside the grid; a grid too tall for the strip is
        fullscreen with no icon.
        """
        icon = centered_icon("github", ICON_COLOR)
        if self._grid_rows is None:
            return self._no_data.render(icon=icon)
        _weeks, size = MODES[self.mode]
        height = DAYS * size
        if height > BOTTOM_HEIGHT:
            # Too tall for the bottom strip: the grid takes the whole panel, centred top to bottom.
            grid = Grid(x=0, y=(MATRIX_HEIGHT - height) // 2, rows=self._grid_rows, colors=SHADES)
            return AppFrame(icon=None, rows=[grid], fullscreen=True)
        # In the strip, centred in the bottom strip's height.
        grid = Grid(x=0, y=BOTTOM_Y + (BOTTOM_HEIGHT - height) // 2, rows=self._grid_rows, colors=SHADES)
        return AppFrame(icon=icon, rows=[grid])
