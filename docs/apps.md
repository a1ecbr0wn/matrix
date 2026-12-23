---
layout: docs
title: "Apps | matrix"
---

## Apps

Every app is one entry in `app`. You may list an app more than once with
different options, such as one `bus` entry per route.

The pictures are drawn by the simulator from the example under each one, with
made-up data except for `github_grid`. The clock at the top left is the board's
own, and stays up beside every app that does not use the whole panel.

To write one of your own, see [Create an app](create-an-app).

### world_clock

The time in another city: your label in small light grey over the time in large
green, with an analogue clock icon at the top right.

![The world_clock app on the panel](img/apps/world_clock.png)

```json
{"type": "world_clock", "tz": "America/New_York", "label": "NY"}
```

`tz` is a [timezone name](configuration#configuration); `label` is the short text
shown above the time.
Needs no key and no network.

### date

Today's date, with a calendar icon: the month in small light grey over the day in
large green, such as `WED 23` under `DECEMBER`.

![The date app on the panel](img/apps/date.png)

```json
{"type": "date"}
```

`tz` is optional: the timezone whose date is shown, one of the [timezone
names](configuration). The default is the local clock's. Needs no key and no
network.

[Create an app](create-an-app) uses this app as its example.

### weather

Current conditions and temperature in °C for a place, with a weather icon (sun,
cloud, rain, thunderstorm, snow, fog).

![The weather app on the panel](img/apps/weather.png)

```json
{"type": "weather", "location": "London,UK"}
```

`location` is an OpenWeather `q` value: a city, optionally with a country code.
Needs `api_keys.openweather` ([how to get one](configuration#openweather)).
Refreshes every 10 minutes. If a working key still gives no data, try `London,GB`:
the ISO code for the United Kingdom is `GB`.

### bus

The next arrivals of one London bus route at one stop, as minutes: the soonest in
white, and up to three later ones below it (fewer if they do not fit).

![The bus app on the panel](img/apps/bus.png)

```json
{"type": "bus", "stop_id": "490016256S", "line": "493"}
```

`stop_id` is the TfL stop's id and `line` the route (string or number); both are
required. Add one entry per route you want at a stop. Find a stop id with
`https://api.tfl.gov.uk/StopPoint/Search?query=<place>&modes=bus`. Uses TfL's
API; `api_keys.tfl` is optional (anonymous requests work, a key raises the rate
limit; see [API keys](configuration#tfl)). Refreshes every 30 seconds. A line with
no buses due, or a line that does not serve the stop, shows "NO BUS DATA".

### tube_status

The service status of one London Underground line, as GOOD, MINOR or SEVERE, in
the line's colour.

![The tube_status app on the panel](img/apps/tube_status.png)

```json
{"type": "tube_status", "line_id": "district"}
```

`line_id` is TfL's line id: `bakerloo`, `central`, `circle`, `district`,
`hammersmith-city`, `jubilee`, `metropolitan`, `northern`, `piccadilly`,
`victoria`, `waterloo-city` or `elizabeth`. Other ids work but are drawn in
grey. Uses TfL; `api_keys.tfl` optional. Refreshes every 30 seconds.

### tube_station

The next London Underground trains of one line at one station, heading one way:
your label small on the first row, and under it the minutes of the soonest train
and as many later ones as fit large (`3M 9M 15M`: three trains at most, fewer when
the minutes are longer). Both rows are in the line's colour, as in `tube_status`
(white for the Northern line, whose own colour is black).

![The tube_station app on the panel](img/apps/tube_station.png)

```json
{
  "type": "tube_station",
  "station_id": "940GZZLUSFS",
  "line_id": "district",
  "direction": "eastbound",
  "label": "SFS"
}
```

`station_id` is the TfL station id, `line_id` as for `tube_status`, `direction`
the start of the platform name (`eastbound`, `westbound`, `northbound`,
`southbound`; case ignored) and `label` up to sixteen characters shown on the first
row (default: the first three letters of the line). Uses TfL; `api_keys.tfl`
optional. Refreshes every 30 seconds.

### uk_train_status

Whether National Rail services between two stations are running well, shown as
GOOD, MINOR or SEVERE (a cancelled service is SEVERE, a delayed one MINOR), from
the next departures.

![The uk_train_status app on the panel](img/apps/uk_train_status.png)

```json
{"type": "uk_train_status", "from_station": "VIC", "to_station": "BMS"}
```

Both are three-letter station codes. Uses National Rail's Live Departure Board
on the Rail Data Marketplace; `api_keys.national_rail` is required ([how to get
one](configuration#national-rail)) and is sent in
the `x-apikey` header. Refreshes every 30 seconds. The old `trains` type is no
longer accepted.

### uk_train_station

The next trains leaving one station, counted down like the bus and Underground
apps: the soonest large on the first row as the minutes to it and its
destination (`7M LONDON WATERLOO`, which scrolls), and under it, small, the
minutes to the next two (`THEN 13M,14M`). The minutes count to the expected
time, on UK time, and fall as the minutes pass between fetches. The row is
white when the train is on time, amber when it differs from the timetable, and
a cancelled train shows `CANC` in red.

![The uk_train_station app on the panel](img/apps/uk_train_station.png)

```json
{"type": "uk_train_station", "station": "WIM", "to_station": "WAT"}
```

`station` is a three-letter station code, and `to_station`, optional, keeps only
trains calling at that station. Uses the same service and key as `uk_train_status`.
Refreshes every 30 seconds.

### football

The next fixture of a team, then the score while it is in play, from
[TheSportsDB](https://www.thesportsdb.com)'s free API, which needs no key. The
match text is long, so it scrolls.

![The football app on the panel](img/apps/football.png)

```json
{
  "type": "football",
  "team_id": "134241",
  "team_label": "AFCW",
  "team_name": "AFC Wimbledon"
}
```

- `team_id`: the team's TheSportsDB id. Find it with
  `https://www.thesportsdb.com/api/v1/json/123/searchteams.php?t=<team name>`
  (the `idTeam` field). An id from another provider is a different team.
- `team_label` and `team_name`: a short and a full name for the team. Both are
  required, but the panel shows the team names TheSportsDB returns for the
  match, not these.
- `tz`: timezone for the kickoff time (optional; the local clock's by default).

The app asks once an hour, starts asking every 2 minutes once the kickoff time
has passed, and keeps showing the last fixture if a request fails. It is skipped
when there is no fixture to show.

### countdown

The days until the next of your events, with a calendar icon: `5 DAYS` under
`UNTIL CHRISTMAS DAY`, and `TODAY IS` over the event's name on the day itself.
The day after an event it counts down to the next one in your list.

![The countdown app on the panel](img/apps/countdown.png)

```json
{
  "type": "countdown",
  "events": [
    {"name": "Christmas Day", "date": "12-25"},
    {"name": "Summer holiday", "date": "2027-07-10"}
  ]
}
```

`events` is a list with at least one event, each with a `name` (shown in
capitals) and a `date`. A `date` of `MM-DD` is an event that happens every year;
`YYYY-MM-DD` happens once and is dropped after the day. Days are counted on the
local clock's date, so the count changes at local midnight. When two events fall
on the same day, the one listed first is shown.

A yearly `02-29` event is shown only in a leap year, and counted down to like
any other until the day has passed; in other years it is left out. When no event
is upcoming (every one-off has passed, say) the app is skipped. A missing or
empty list, a missing name, or a date that does not exist (`02-30`) stops the
board at startup with an error naming the event. Needs no key and no network.

### wifi_qr

A QR code on the right of the panel that a phone camera reads to join a WiFi
network, so a guest does not have to type the password. The clock stays at the
top left, with the network's name and its password under it in small text, as
you typed them, so a guest can type them in if the camera cannot read the code.
Beside the code there is room for 8 characters, so a longer name or password
scrolls a character at a time, and the display moves on once both have been
shown. An open network shows only its name.

![The wifi_qr app on the panel](img/apps/wifi_qr.png)

```json
{
  "type": "wifi_qr",
  "ssid": "GuestNet",
  "password": "change-me-please"
}
```

- `ssid`: the network's name (up to 32 bytes).
- `password`: 8 to 63 characters. Not needed for an open network.
- `security`: `WPA` (the default, for WPA and WPA2 networks; WPA3 is untested)
  or `nopass` for an open network.
- `hidden`: `true` for a network that does not broadcast its name (`false` by
  default).

The code is drawn at one pixel per module, the largest the panel's height
allows, so the name and password must fit it. The whole payload,
`WIFI:T:WPA;S:<ssid>;P:<password>;;`, may be at most 53 bytes: 18 for the
framing (7 more for a `hidden` network), which leaves about 35 characters for
the name and the password together (about 28 if `hidden`). A `\`, `;`, `,`,
`"` or `:` in either counts twice because it is escaped. A longer entry, an
invalid one (a password under 8 characters, an unknown `security`) or a missing
library stops the board at startup with an error saying why. Needs no key and
no network.

The password is kept in `config.json` in plain text (the control API's
`GET /config` returns it to anyone with the token), and the panel shows the
code to anyone who can see it, so use it for a guest network. The app needs the
`adafruit_miniqr` library on the board (see [install.md](install)); a board
whose `config.json` has no `wifi_qr` entry does not need it.

### github_grid

Your GitHub contributions for the past months, as a grid of green squares: the
brighter the green, the more contributions that day. It reads your public
profile's contributions page, so needs no key.

![The github_grid app on the panel](img/apps/github_grid.png)

```json
{"type": "github_grid", "username": "a1ecbr0wn", "mode": "strip"}
```

`username` is a GitHub login. `mode` is `"strip"` (default: 32 weeks, 2 pixels a
day, under the clock with the GitHub icon beside it) or `"full"` (16 weeks, 4
pixels a day, using the whole panel and hiding the clock). Refreshes hourly,
retrying after 5 minutes if it fails.

With `mode` `"full"`:

![The github_grid app in full mode](img/apps/github_grid_full.png)

### stock_chart

One symbol's day: its ticker in the top right, the price (or the change) beneath
it, and the day's graph across the bottom half, with the clock still top-left.
The line is green when the last close is at or above the previous close and red
when below, with the area under it filled in a dimmer shade of the same colour
and the previous close as a dotted line. It reads Yahoo's public chart endpoint,
so needs no key.

![The stock_chart app on the panel](img/apps/stock_chart.png)

```json
{"type": "stock_chart", "symbol": "NVDA", "show": "price"}
```

`symbol` is anything Yahoo knows: a share with its exchange suffix (`NVDA`,
`VOD.L`), an index (`^GSPC`, `^VIX`), a currency pair (`GBPUSD=X`), a future
(`GC=F`) or a crypto pair (`BTC-USD`). It is letters, digits and `. ^ - =`, at
most 20 characters. `label` (optional) is shown instead of the ticker, which is
the symbol without a leading `^`. `show` is `"price"` (default) or `"change"`,
the day's change as a percentage. The graph is the most recent trading day, so
outside market hours it shows the last session. Refreshes every 5 minutes while
the market is open and hourly while it is closed, retrying after 5 minutes if it
fails (hourly for a symbol Yahoo does not know). Prices are in the market's own
unit, so a London share is in pence.

### stock_list

Several stock symbols and how far each has moved on the day, in green or red.

![The stock_list app on the panel](img/apps/stock_list.png)

```json
{"type": "stock_list", "symbols": ["^GSPC", {"symbol": "^IXIC", "label": "NASDAQ"}, "VOD.L"], "mode": "strip"}
```

`symbols` are Yahoo symbols as for `stock_chart`, each as text or as an object
with a `symbol` and an optional `label` (default: the ticker). `mode` is
`"strip"` (default: the clock stays up with a chart icon in the top right, and
the bottom half shows two symbols in the large font or three in the small one) or
`"full"` (two to four symbols in the large font, using the whole panel and hiding
the clock). So `strip` takes 2 or 3 symbols and `full` takes 2 to 4. Extra
symbols are left out and a warning is logged; fewer than 2 makes the
configuration invalid, so the board refuses it. For more symbols, add another
`stock_list` entry. A symbol with no quote yet shows `--` and does not affect the
others; after a failure its last quote stays. Each symbol refreshes every 2
minutes while its market is open and hourly while it is closed, one request per
symbol.

With `mode` `"full"` and a fourth symbol, `GBPUSD=X`:

![The stock_list app in full mode with four symbols](img/apps/stock_list_full.png)

Both apps use Yahoo's chart endpoint, which Yahoo does not document or support:
it can change or stop working without notice, and its terms are those of a
personal tool, so it is not for anything commercial.

### claude_usage

How much of a Claude subscription's 5-hour and 7-day limits is used, as two bars
under the clock with the percentages beside them. A bar is green, amber from 70%
and red from 90%.

![The claude_usage app on the panel](img/apps/claude_usage.png)

**This app needs a computer as well as the board.** The board can't fetch the
numbers itself: `matrixctl`, running on a computer with
[Claude Code](https://claude.com/claude-code) signed in to a Claude subscription,
sends them to the board's [control API](remote-control). To send them every five
minutes, on macOS or Linux, run this once on that computer:

```sh
matrixctl claude-usage install
```

See [Claude usage](cli#claude-usage) for the details.

```json
{"type": "claude_usage"}
```

It has no settings. Until the first numbers arrive, and after a restart until the
next ones, the app shows `NO CLAUDE DATA`. A limit with no number, or whose
number is more than 30 minutes old, shows `--`, which is also what you see if the
computer is off or asleep for that long.
