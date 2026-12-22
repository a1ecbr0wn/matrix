# Matrix display

A weather and transport ticker for a 64x32 RGB LED panel, run by an Adafruit
Matrix Portal S3 with CircuitPython.

**To put it on a board, see [INSTALL.md](INSTALL.md)** (firmware, libraries,
copying the code, reading the console with `screen`).

The top of the panel always shows the local clock. Below it, and beside it in
the icon area, the display cycles through the apps you list in `config.json`,
one after another.

## Configuration

Settings live in two files on the board's `CIRCUITPY` drive:

- `settings.toml` holds only the Wi-Fi name and password (`CIRCUITPY_WIFI_SSID`,
  `CIRCUITPY_WIFI_PASSWORD`); see `settings.toml.example`.
- `config.json` holds everything else; see `config.json.example` for every
  option. Changes take effect when the board reloads (save the file, or press
  Ctrl-D in the console). To change it from another machine, see [Remote
  control](#remote-control).

The board keeps the drive read-only to your computer so that it can save the
configuration itself; see [Editing over USB](#editing-over-usb).

```json
{
  "hostname": "matrix-display",
  "local_clock": {"tz": "Europe/London", "label": "LDN"},
  "display": {"brightness": 1.0, "color_mode": "RGB", "app_cycle_interval": 10},
  "api_keys": {"openweather": "...", "tfl": "...", "national_rail": "..."},
  "app": [{"name": "london", "type": "weather", "location": "London,UK"}]
}
```

- `hostname`: Network name the board uses on Wi-Fi. Optional.
- `control_api`: The remote control API; see [Remote control](#remote-control).
  `token` (at least 16 characters) switches it on, `port` defaults to 5000.
- `usb_edit`: `true` keeps the drive writable from a computer; see [Editing over
  USB](#editing-over-usb). Optional, default `false`.
- `test_mode`: Present in the example file; the board does not read it.
- `local_clock`: `tz` and `label` of the clock at the top of the panel.
  Required. `tz` must be one of the names below.
- `display.brightness`: 0.0 to 1.0; see [Brightness](#brightness). Default 1.0.
- `display.color_mode`: Channel order correction; see [Panel colour
  order](#panel-colour-order). Default `RGB`.
- `display.night`: Clock-only dimmed mode between two times; see [Night
  mode](#night-mode). Optional.
- `display.animation_fps`: Upper limit on the main loop's frames a second
  (default 60). The board manages far fewer, so it rarely matters.
- `display.app_cycle_interval`: Seconds each app stays on screen (default 10).
  An app with a scrolling row stays until the row has shown all its text.
- `display.off_start_hour`, `display.off_end_hour`: Hours (0-23, local time)
  between which the panel is blank. The window may wrap past midnight. `null`
  for no off window.
- `api_keys`: Keys for the services the apps call; see each app.
- `app`: The apps to show, in order; see [Settings every app
  accepts](#settings-every-app-accepts). An older config that calls this list
  `cycle` still loads, and the console logs a line saying so; a config with both
  `app` and `cycle` is rejected.

**Timezone names** (`local_clock.tz` and any `tz` in an `app` entry):
`America/Chicago`, `America/Denver`, `America/Los_Angeles`, `America/New_York`,
`Asia/Dubai`, `Asia/Hong_Kong`, `Asia/Kolkata`, `Asia/Singapore`, `Asia/Tokyo`,
`Australia/Sydney`, `Europe/Berlin`, `Europe/London`, `Europe/Paris`, `UTC`.
Daylight saving is built in. Any other name stops the board at startup with an
error naming it.

### Settings every app accepts

Each entry in `app` is an object with a `type` and the options of that app,
plus these optional ones:

- `name`: A name for this entry, so that a tool can refer to it by name and not
  by its position in the list. Lowercase letters, digits and hyphens, starting
  with a letter or digit, and unique within the list (`southfields`, `gh-strip`).
  The app ignores it.
- `cycle_seconds`: How long this app stays on screen, instead of
  `display.app_cycle_interval`.
- `active_days`: Days the app is shown: a list such as `["MON", "TUE"]` or a
  string `"MON,TUE"`. Names are `MON` to `SUN`.
- `active_start_hour`, `active_end_hour`: Hours (0-23, local time) the app is
  shown, `[start, end)`; wraps past midnight. Both must be set.

An app outside its days or hours is skipped. Some apps are also skipped while
they have nothing to show (a football team with no match to show, for example).

When an app has no data yet, for example while a key is still activating, it
shows a grey `NO ... DATA` message. Text wider than the panel starts at its left
edge, pauses a second, scrolls left until its end shows, holds for a second,
scrolls back to its start, pauses, scrolls to its end again and holds there for
a second, and then the display moves on.

## Apps

Every app is one entry in `app`. You may list an app more than once with
different options, such as one `bus` entry per route.

### world_clock

The time in another city: your label in small light grey over the time in large
green, with an analogue clock icon at the top right.

```json
{"type": "world_clock", "tz": "America/New_York", "label": "NY"}
```

`tz` is a timezone name from the list above; `label` is the short text shown
above the time.
Needs no key and no network.

### weather

Current conditions and temperature in °C for a place, with a weather icon (sun,
cloud, rain, thunderstorm, snow, fog).

```json
{"type": "weather", "location": "London,UK"}
```

`location` is an OpenWeather `q` value: a city, optionally with a country code.
Needs `api_keys.openweather` ([how to get one](#weather-api-key)). Refreshes
every 10 minutes. If a working key still gives no data, try `London,GB`: the ISO
code for the United Kingdom is `GB`.

### bus

The next arrivals of one bus route at one stop, as minutes: the soonest in
white, and up to three later ones below it (fewer if they do not fit).

```json
{"type": "bus", "stop_id": "490016256S", "line": "493"}
```

`stop_id` is the TfL stop's id and `line` the route (string or number); both are
required. Add one entry per route you want at a stop. Find a stop id with
`https://api.tfl.gov.uk/StopPoint/Search?query=<place>&modes=bus`. Uses TfL's
API; `api_keys.tfl` is optional (anonymous requests work, a key raises the rate
limit). Refreshes every 30 seconds. A line with no buses due, or a line that
does not serve the stop, shows "NO BUS DATA".

### tube_status

The service status of one London Underground line, as GOOD, MINOR or SEVERE, in
the line's colour.

```json
{"type": "tube_status", "line_id": "district"}
```

`line_id` is TfL's line id: `bakerloo`, `central`, `circle`, `district`,
`hammersmith-city`, `jubilee`, `metropolitan`, `northern`, `piccadilly`,
`victoria`, `waterloo-city` or `elizabeth`. Other ids work but are drawn in
grey. Uses TfL; `api_keys.tfl` optional. Refreshes every 30 seconds.

### tube_station

The next trains of one line at one station, heading one way: your label small on
the first row, and under it the minutes of the soonest train and as many later
ones as fit large (`3M 9M 15M`: three trains at most, fewer when the minutes
are longer). Both rows are in the line's colour, as in `tube_status` (white for
the Northern line, whose own colour is black).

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

```json
{"type": "uk_train_status", "from_station": "VIC", "to_station": "BMS"}
```

Both are three-letter station codes. Uses National Rail's Live Departure Board
on the Rail Data Marketplace; `api_keys.national_rail` is required and is sent in
the `x-apikey` header. Refreshes every 30 seconds. (This app was called `trains`.)

### uk_train_station

The next trains leaving one station, counted down like the bus and Underground
apps: the soonest large on the first row as the minutes to it and its
destination (`7M LONDON WATERLOO`, which scrolls), and under it, small, the
minutes to the next two (`THEN 13M,14M`). The minutes count to the expected
time, on UK time, and fall as the minutes pass between fetches. The row is
white when the train is on time, amber when it differs from the timetable, and
a cancelled train shows `CANC` in red.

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
`adafruit_miniqr` library on the board (see [INSTALL.md](INSTALL.md)); a board
whose `config.json` has no `wifi_qr` entry does not need it.

### github_grid

Your GitHub contributions for the past months, as a grid of green squares: the
brighter the green, the more contributions that day. It reads your public
profile's contributions page, so needs no key.

```json
{"type": "github_grid", "username": "octocat", "mode": "strip"}
```

`username` is a GitHub login. `mode` is `"strip"` (default: 32 weeks, 2 pixels a
day, under the clock with the GitHub icon beside it) or `"full"` (16 weeks, 4
pixels a day, using the whole panel and hiding the clock). Refreshes hourly,
retrying after 5 minutes if it fails.

## Weather API key

The weather app needs an OpenWeather key.

1. Create a free account at [openweathermap.org](https://openweathermap.org) and
   verify your email.
2. The key is in the welcome email and on the **API keys** page of your account.
3. Put it in `config.json` on the board as `api_keys.openweather`, then reload
   the board.

A new key can take up to 2 hours to activate. Until it does, the console shows
`weather_<location>: HTTP 401` and the panel shows "NO WEATHER DATA". The free
plan allows 60 calls a minute, and the app makes about 144 a day.

## Remote control

With `control_api.token` set, the board serves an HTTP API on port 5000 (or
`control_api.port`) and advertises itself as `<hostname>.local` and as the
service `_matrix-display._tcp`. It is meant for the local network and sends the
token in clear text, so reach it from elsewhere through a tunnel, not by opening
the port. Without a token of at least 16 characters the API does not start.

Every request carries `Authorization: Bearer <token>`; a missing or wrong token
gets `401` and nothing else. Everything is under `/v1/`; `GET /versions` is the
one path without a version.

| Request | What it does |
| --- | --- |
| `GET /v1/status` | API version, CircuitPython version, uptime, free memory, the app on screen, `config_state` (`ok` or `fallback`) and why |
| `GET /v1/config` | The running configuration with the secrets shown as `"<hidden>"` |
| `PUT /v1/config` | Replace the whole configuration: it is checked first, saved with the old one kept as `config.json.bak`, and the board reloads |
| `GET /v1/log` | The last 100 log lines, with `since`, `limit` and `boot` to carry on from a point |
| `POST /v1/reload` | Reload the board |
| `POST /v1/reboot` | Reboot the board: a full reset that runs `boot.py` again, which a reload does not |
| `POST /v1/update/check` | Ask the board to look for a newer release; answers `202`, or `409` with the reason |
| `POST /v1/update/apply` | Ask the board to install the latest release now; answers `202`, or `409` with the reason |

`GET /v1/status` also carries an `update` block: `state` (`idle`, `disabled`,
`usb` or `pending`), `version`, `latest`, `checked`, `result` and `ok`.

The secrets are `api_keys.*` and `control_api.token`. They are never returned.
Send `"<hidden>"` back in a `PUT` to keep the stored value, or a new value to
replace it.

A `PUT` is answered with `422` and every problem named by its path when the
configuration is invalid, `409` when the flash cannot be written, `400` when the
body is not JSON and `413` over 32 KB. If the saved `config.json` cannot be
loaded at start-up the board uses `config.json.bak` and says so on `/v1/status`;
if that fails too it runs the clock alone with the same token, so you can still
replace the configuration over the network. `curl` needs `-H "Expect:"` on a
`PUT` over 1 KB, because the board's HTTP server does not support `Expect:
100-continue`.

### `matrixctl`

On macOS and Linux (x86_64 and arm64) one command installs the latest release,
with no Rust toolchain and no `sudo`:

```sh
curl --proto '=https' --tlsv1.2 -fsSL https://github.com/a1ecbr0wn/matrix/releases/latest/download/install.sh | sh
```

It puts `matrixctl` in `~/.local/bin` (or `$MATRIXCTL_INSTALL_DIR`), checks the
archive's SHA-256 against the release's `.sha` file before it installs anything,
and says if that directory is not on your `PATH`; it does not edit any shell
start-up file. Add `-s -- v0.5.0` after `sh` to install a particular release.
Only glibc Linux is covered, so Alpine and other musl systems need `cargo install`.
On Windows, download `matrixctl-x86_64-pc-windows-msvc.zip` from the
[latest release](https://github.com/a1ecbr0wn/matrix/releases/latest) and put
`matrixctl.exe` on your `PATH`. Once it is installed, `matrixctl update cli`
keeps it up to date.

`cli/` holds `matrixctl`, a command-line tool for the API (`cargo build
--release` in `cli/`, or `cargo install --path cli`). It needs the board's URL
and token, from `--url`, `MATRIXCTL_URL` and `MATRIXCTL_TOKEN`, or from
`~/.config/matrixctl/config.toml` (under `%USERPROFILE%` on Windows) with `url`,
`token` or `token_cmd` (a command that prints the token, run with `sh -c`, or
`cmd /C` on Windows). `config edit` opens `$VISUAL`, else `$EDITOR`, else a
default editor for the platform (`notepad` on Windows). With no URL it browses
for a board and uses the only one it finds. On macOS the terminal needs Local
Network permission (System Settings, Privacy & Security) for discovery and for
reaching the board.

```sh
matrixctl discover                 # list the boards on the network
matrixctl status
matrixctl config show              # secrets are masked
matrixctl config get app.london.location
matrixctl config set app.london.location '"Paris,FR"'
matrixctl config edit              # opens $EDITOR on the whole configuration
matrixctl config validate file.json
matrixctl config push file.json    # replace the configuration
matrixctl app list                 # apps are addressed by their `name`
matrixctl log show
matrixctl log follow               # carries on across reloads
matrixctl reload
matrixctl reboot                   # a full reset, so boot.py runs again
matrixctl update check             # look for a newer release
matrixctl update apply             # install the latest release now
matrixctl update cli               # update matrixctl itself to the latest release
matrixctl update cli v0.5.0        # install exactly that release, newer or older
matrixctl version                  # this tool's version and the board's
```

Every command takes `--json` for scripts. `config set`, `edit`, `push` and the
`app` commands check the new configuration with the board before saving, then
wait for the board to come back, so a bad value is refused and nothing changes.
Give each app entry a `name` (letters, digits and `-`) so that commands refer to
it by name; `matrixctl app name <index> <name>` names an existing one.

### Updating the board

The board looks for a new release of this repository on GitHub once a day and
installs it by itself, but only inside the night window (`display.night`; with
no night window, at any time). It reads `https://api.github.com` for the latest
release, then the release's `manifest.json`, then downloads only the files that
changed from `raw.githubusercontent.com` at the release's tag. Each file is
checked against the SHA-256 in the manifest as it arrives, and nothing is
installed unless all of them match. `config.json`, `settings.toml`, `lib/` and
`fonts/` are never touched. The only protection is HTTPS: the files are not
signed.

```json
"update": {"enabled": true, "repo": "a1ecbr0wn/matrix"}
```

Set `enabled` to `false` to stop it, or `repo` to follow a fork. The board shows
which release it runs in `matrixctl status` and `matrixctl version`.

Every answer the board gives to an authenticated request carries the release it
runs in an `X-Matrix-Release` header (none on a board with no `VERSION` file).
When that release is newer than `matrixctl`, the command prints one line on
stderr after its own output, so scripts and `--json` output are unchanged:

```sh
note: board v0.4.0; matrixctl v0.3.5; run `matrixctl update cli` to update to the latest version
```

`matrixctl update cli` replaces the running `matrixctl` with a release from this
repository's GitHub releases, and needs no board, URL or token. With no release
it installs the latest, and only when that is newer than the tool; with one
(`v0.5.0` or `0.5.0`) it installs exactly that release, so it can also go back
to an older one. It downloads the archive for the platform and checks its
SHA-256 against the digest GitHub records for it, which catches a damaged
download but not a changed release, since GitHub recomputes the digest when an
asset is replaced. A release whose archive has no recorded digest (GitHub began
recording them in mid-2025) is refused. The archives are not signed. The directory
of the running tool must be writable by the user; the command does not use `sudo`.

While a release downloads and installs, the panel shows `UPDATING` (at the night
brightness inside the night window, and not at all while the display is off). Every
start-up, including the restart after an update, shows `MATRIX` over the release
the board runs, or `dev` when it has no `VERSION` file, until the first frame is
drawn. The splash is dimmed to the lower of `display.brightness` and the night
brightness, because the time is not known that early; a start-up inside the
display-off window therefore lights the splash until the first frame turns the
panel off.

An install replaces the changed files, keeping the old ones under `/previous`,
writes the new tag to `VERSION` and restarts. The new release then has to run:
if it fails to start twice, the third power-up puts the old release back and
that tag is never tried again. A release that crashes leaves the board blank
and not answering, and it does not restart itself, so you have to unplug and
replug it twice to get the old release back. A release that is still running after
a minute with Wi-Fi up confirms itself. If the board is stopped part-way through
an install, the next power-up puts the old files back.

No update happens, and `matrixctl update` answers `409`, while:

- `update.enabled` is `false`;
- the drive is writable from a computer (`usb_edit`; see below), because the
  board cannot write then;
- a release has been installed but has not confirmed itself yet;
- the board has no `VERSION` file (a development board), except through
  `matrixctl update apply`.

`matrixctl update check` makes the board look now and report what it found.
`matrixctl update apply` installs the latest release now, whatever the time.

If a release breaks the board so badly that rollback does not help, make the
drive writable (below) and copy the files of an earlier release over it, as in
INSTALL.md.

### Editing over USB

CircuitPython makes the flash read-only to the board whenever USB power is
attached, which would stop the API saving. `boot.py` therefore gives the flash
to the board, and a computer then sees the `CIRCUITPY` drive as read-only: you
can read from it, but copying files to it fails. `boot.py` runs only on a power
cycle or Reset, not on the reload that follows a save, so copy it over, then
unplug and replug the board.

To change files from a computer, make the drive writable by any of these:

- Set `"usb_edit": true` in `config.json` (with `matrixctl config set usb_edit
  true`), then power-cycle the board. Set it back to `false` to let the API
  save again.
- Hold the board's UP button while it powers up. The button is on the board
  itself; with the board in a case this may mean opening it.
- A `config.json` the board cannot read at power-up (missing, not valid JSON or
  not an object) also leaves the drive writable, so a damaged file can never
  lock you out.
- Safe mode: double-click Reset (the status LED turns yellow). `boot.py` does
  not run in safe mode, so the drive is writable.
- The serial console (see [Debugging on the board](#debugging-on-the-board)):
  press a key to enter the REPL; the board holds the flash there, so
  `import os; os.remove("/boot.py")` removes the file, and a power cycle gives
  the drive back to the computer for good.

While the drive is writable from a computer the board cannot save, and `PUT
/v1/config` answers `409` with "the flash is read-only". Reading the status,
configuration and log works either way.

## Debugging on the board

The board prints tracebacks and anything the code `print`s to its serial
console. Read it from the Mac the board is plugged into.

1. Find the board's port: `ls /dev/cu.usb*`. It looks like
   `/dev/cu.usbmodem84722EB801061`.
2. Open the console: `screen /dev/cu.usbmodem84722EB801061 115200`. Use the full
   path; `screen` treats a path that does not exist as a program to run and
   fails with `Cannot exec`.
3. Press Ctrl-D in the window to soft-reload the board and see the output from
   the start of `code.py`. Saving any file on the `CIRCUITPY` drive also reloads
   it, and the Reset button restarts it.
4. Exit with Ctrl-A, then K, then `y`. Exit before unplugging the board, or the
   port stays busy.

If the board reports `Too many display busses`, press Reset once.

### Edit and test

Edit the file in the repository, copy it to the drive, and watch the console:

```sh
cp matrix_apps/hardware/renderer.py /Volumes/CIRCUITPY/matrix_apps/hardware/
fd -H -t f '^\._' /Volumes/CIRCUITPY -X rm -f
```

The second command removes the `._*` files macOS leaves on the drive; the board
does not use them.

## Brightness

Set `display.brightness` in `config.json` to dim the panel, from `0.0` (dark) to
`1.0` (full, the default):

```json
"display": {"brightness": 0.5}
```

Every colour is multiplied by this number before it is sent to the panel. The
panel has only 64 levels a channel, so at low values the dimmest shades merge:
the GitHub grid's five greens are clearly distinct at `1.0` but not at `0.25`. A
value outside 0.0 to 1.0 stops the board at startup with an error naming it.

## Night mode

Between a start and an end time the panel shows only the clock, at a brightness
of its own:

```json
"display": {
  "brightness": 1.0,
  "night": {"start": "22:30", "end": "07:00", "brightness": 0.2}
}
```

The times are 24 hour `HH:MM` in the local clock's timezone, and the window
wraps past midnight. The night `brightness` replaces `display.brightness` while
it lasts. No app is drawn, not even a full screen one, but the apps keep
fetching and cycling, so fresh data shows when the window ends. Leave `night`
out for no night mode; a start equal to the end is an empty window. The off
window (`off_start_hour`, `off_end_hour`) still blanks the panel and wins if
both apply. A malformed `night` entry stops the board at startup with an error
naming it.

## Panel colour order

Some panels show the red, green and blue channels they are sent in a different
order, so every colour looks wrong. Set `display.color_mode` in `config.json` to
correct it, then reload the board:

```json
"display": {"color_mode": "BRG"}
```

The default is `"RGB"`, which changes nothing. The other values are `RBG`,
`GRB`, `GBR`, `BRG` and `BGR`. A value that is not one of these stops the board
at startup with an error naming it.

To choose the value, look at a colour the code sends as pure red, such as the
bus icon, and note what the panel shows. Then do the same for green and blue. If
red shows as blue, green as red and blue as green, the value is `BRG`: the
letters are what the panel shows for the channels the code sends as red, green
and blue, in that order. The panel in use needs `BRG`.
