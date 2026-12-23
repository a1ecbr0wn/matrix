---
layout: docs
title: "Create an app | matrix"
---

## Create an app

An app is one small Python class: it works out what to show and says what to
draw. This page covers what makes a good one, how they work, and a complete
example that you can run on your computer without a board.

### Design ethos

- **One app answers one question**, and you can read the answer at a glance from
  across the room: when is my bus, is my train late, what is the temperature.
- **Keep the clock on show.** Apps that leave the clock in the top left are
  preferred. Use the whole panel only when the content needs it, as a list of four
  stocks does.
- **Keep to the same layout**, so every app is read in the same way: an icon says
  which app it is, small grey text gives the context, and large coloured text
  gives the answer.
- **Colour means something**: green is good, amber is a warning and red is a
  problem. Otherwise use the colours people already know, such as the red of a
  London bus.
- **Say nothing when there is nothing to say.** An app with nothing to show drops
  out of the cycle, and one with no data says so. Never show old data as if it
  were current.
- **Be gentle with other people's services.** Fetch no more often than the answer
  changes, and prefer a service that needs no key, as that is one thing less to
  set up.

### How an app works

The panel is 64 pixels wide and 32 high:

```text
x=0            x=32          x=63
+--------------+--------------+  y=0
| clock        | icon         |
+--------------+--------------+  y=16
| first row of text           |
| second row of text          |  y=24
+-----------------------------+  y=31
```

The clock is drawn for you. The rest belongs to the app on screen, which is a
subclass of `App` in `matrix_apps/apps/base.py`:

| Method | What it does |
| --- | --- |
| `update(now, session)` | Gets the data. While the panel is on it is called for every app on every pass of the main loop, on screen or not, so an app that fetches must keep its own timer and return at once when nothing is due |
| `render(now)` | Returns an `AppFrame`: an icon and up to two rows of text. It is called for every frame the app is on screen, so it must be quick and must not fetch |
| `has_content(now)` | Returns `False` to leave the app out of the cycle for now. Optional; the default is `True` |

`now` is the current time in UTC. `session` makes web requests, with
`session.get(url)`; it is `None` in the simulator without `test_mode`, so check
for that first.

An app never touches the panel itself. It describes what to draw, and the same
description is drawn by the board and by the simulator.

There are two sizes of text. `small` characters are 4 pixels wide with their gap,
so 16 fit across the panel, and `large` are 6, so 10 fit. For text that may be
wider than that use a `ScrollingRow`, as `countdown.py` does, and list it in
`scroll_rows` so that the app stays on screen until all of it has been shown.

### An example: today's date

The [`date` app](apps#date) shows the month in small grey text and the day in
large green text. It needs no network, no key and only one optional setting, so
it is a good one to start from. It is already in the repository: these are the steps
that made it, so for your own app use its name wherever you see `date`.

![The date app on the panel](img/apps/date.png)

#### 1. Write the app

This is `matrix_apps/apps/date.py`:

```python
from ..core.clock import to_local
from ..core.draw_commands import AppFrame, Text, centered_x
from ..core.layout import MATRIX_WIDTH, ROW1_Y, ROW2_Y
from ..core.pixel_icons import centered_icon
from .base import App

DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
MONTHS = (
    "JANUARY",
    "FEBRUARY",
    "MARCH",
    "APRIL",
    "MAY",
    "JUNE",
    "JULY",
    "AUGUST",
    "SEPTEMBER",
    "OCTOBER",
    "NOVEMBER",
    "DECEMBER",
)


def _row(text, y, color, size):
    """A row of text in the middle of the panel."""
    return Text(x=centered_x(text, size, MATRIX_WIDTH), y=y, text=text, color=color, size=size)


class DateApp(App):
    """Today's date in one timezone: the month over the day."""

    def __init__(self, tz):
        self.name = "date"
        self.tz = tz

    def update(self, now, session):
        """Nothing to fetch: the date comes from the clock."""

    def render(self, now):
        """A calendar icon, the month in small light grey and the day in large green."""
        today = to_local(now, self.tz)
        return AppFrame(
            icon=centered_icon("calendar", self.dot_color),
            rows=[
                _row(MONTHS[today.month - 1], ROW1_Y, "#a0a0a0", "small"),
                _row("%s %d" % (DAYS[today.weekday()], today.day), ROW2_Y, self.dot_color, "large"),
            ],
        )
```

`calendar` is one of the icons in `matrix_apps/core/pixel_icons.py`. To draw your
own, add it to `ICONS` there: each string is a row of pixels, `0` is off and `1`
is on. It has to fit in 32 by 16 pixels.

#### 2. Register it

`matrix_apps/core/app_registry.py` turns an entry in `config.json` into an app.
Import the class at the top:

```python
from ..apps.date import DateApp
```

Add a function that builds it from its entry:

```python
def _build_date(instance_config, api_keys, local_tz):
    """Build a DateApp. The tz is optional and defaults to the local clock's.

    Raises ValueError for an unknown timezone.
    """
    return DateApp(check_timezone(instance_config.get("tz", local_tz)))
```

Then add it to `FACTORIES`, where the key is the `type` that people put in their
configuration:

```python
    "date": _build_date,
```

Check the settings here or in the app's constructor, and raise a `ValueError`
that says what is wrong.

#### 3. Run it in the simulator

The simulator draws the panel in a window on your computer, using the same app
code as the board. Set it up once, from the root of the repository:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
```

Make a configuration that has only your app in it, so that you need not wait for
the others. Save this as `date.json` in the folder that holds the repository, not
in the repository itself, so that it is not committed:

```json
{
  "test_mode": true,
  "local_clock": {"tz": "Europe/London", "label": "LDN"},
  "app": [{"type": "date"}]
}
```

Then run the simulator with it, from the root of the repository:

```sh
python -m matrix_apps.simulator ../date.json
```

There is a dot under the panel for each app in the cycle. Click one, or press the
left and right arrow keys, to change app. Close the window to stop. The simulator
does not notice changes to the code, so run it again after each one.

**The simulator never uses the network.** With `"test_mode": true`, `session`
returns the sample answers in `matrix_apps/simulator/test_data.py`, so an app that
fetches needs one there: add an entry to `FIXTURES`, with a part of the URL as the
key and a list of answers as the value. Without an entry the simulator stops with
`No test_mode fixture registered for URL`. With `test_mode` off, `session` is
`None`, which is a good way to see what your app shows when it has no data.

#### 4. Test it

This is `tests/test_date.py`:

```python
from datetime import datetime, timezone

from matrix_apps.core.app_registry import build_app


def _texts(entry, now):
    app = build_app(entry, {}, "Europe/London")
    return [row.text for row in app.render(now).rows]


def test_shows_the_month_over_the_day():
    now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
    assert _texts({"type": "date"}, now) == ["DECEMBER", "WED 23"]


def test_uses_the_date_in_its_own_timezone():
    now = datetime(2026, 12, 23, 20, 0, tzinfo=timezone.utc)
    assert _texts({"type": "date", "tz": "Asia/Tokyo"}, now) == ["DECEMBER", "THU 24"]
```

Run the same checks as the build does. Use `pytest`, not `python -m pytest`, which
finds this repository's `code.py` in place of Python's own `code` module:

```sh
ruff check .
ruff format --check .
pytest
```

#### 5. Try it on a board

Copy your app's file and `app_registry.py`, and `pixel_icons.py` if you added an
icon, to the same paths on the board, as in [changing a file by
hand](install#updating-later). Then add an entry for your app to `app` in the
board's [configuration](configuration).

**An update can undo this.** When the board [updates
itself](cli#updating-the-board) it may put back this repository's
`app_registry.py`, which does not know your app, and the configuration is then no
longer valid. Until your app is in a release, set `update.enabled` to `false`, or
point `update.repo` at a fork that makes its own releases.

### Apps that fetch data

`matrix_apps/apps/bus.py` is a short one to copy the fetching from. What matters:

- **Keep a timer.** Remember when you last fetched, and return at once until
  the next fetch is due, whether or not the last one worked.
- **Fetch little.** Everything on the panel stops while a request is running, and
  the board has little memory, so ask the service for only what you show.
- **Always close the response**, in a `finally`, as the board can have only a few
  connections open.
- **Expect failure.** Catch the errors a bad connection or an unexpected answer
  can cause, by name and not with a bare `except`. Keep the last answer only while
  it is still true, then show that there is no data: `NoDataMarquee` does that.
  `bus.py` does not drop old arrivals; `uk_train_station.py` shows how to.
- **Log changes, not every attempt.** `FetchReport` does this, and takes URLs out
  of error messages. Never log a URL, as it may have a key in it.
- **Take keys from `api_keys`**, which is passed to the function that builds the
  app, so that they stay in one place.

### The board is not a computer

The board runs [CircuitPython](https://circuitpython.org), which leaves out parts
of Python. An app that works in the simulator can still fail on the board, so try
it there before you share it.

- There is no `datetime` or `zoneinfo`. Import `datetime` and `timedelta` from
  `matrix_apps/core/clock.py`, which also has `to_local`. There is no `strftime`,
  which is why the example has its own lists of days and months.
- Many standard modules are missing, and packages from PyPI do not work.
- It is far slower. Work something out once and keep it, not on every `render`.

If your app raises one of the usual errors, such as a `ValueError` or an `OSError`,
the board logs it, leaves that app alone for a minute and carries on with the
others; `matrixctl log show` tells you what went wrong. A mistake such as a
misspelt name (a `NameError`) stops the display and the remote control as well,
so look at the [console](install#watching-the-console-with-screen) instead.

### Share it

Pull requests are welcome; see [Contribute](contribute). Please include:

- the app, its entry in `app_registry.py` and its tests;
- sample answers in `test_data.py`, if it fetches;
- an entry in `config.json.example`;
- a section in `docs/apps.md` with its settings, any key it needs, and a picture
  from the simulator in `docs/img/apps/`.
