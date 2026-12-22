---
layout: docs
title: "Configuration | matrix"
---

## Configuration

Settings live in two files on the board's `CIRCUITPY` drive:

- `settings.toml` holds only the Wi-Fi name and password (`CIRCUITPY_WIFI_SSID`,
  `CIRCUITPY_WIFI_PASSWORD`); see `settings.toml.example`.
- `config.json` holds everything else; see `config.json.example` for every
  option. Changes take effect when the board reloads (save the file, or press
  Ctrl-D in the console). To change it from another machine, see [Remote
  control](remote-control).

The board keeps the drive read-only to your computer so that it can save the
configuration itself; see [Editing over USB](install#editing-over-usb).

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
- `control_api`: The remote control API; see [Remote control](remote-control).
  `token` (at least 16 characters) switches it on, `port` defaults to 5000.
- `usb_edit`: `true` keeps the drive writable from a computer; see [Editing over
  USB](install#editing-over-usb). Optional, default
  `false`.
- `test_mode`: `true` makes the simulator use canned API data instead of the
  network. The board does not read it.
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
- `api_keys`: Keys for the services the apps call; see [API keys](#api-keys).
- `update`: `enabled` and `repo` for the board's self-update; see [Updating the
  board](cli#updating-the-board). Optional.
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

## API keys

Some apps call a service that wants a key. Put each in `config.json` as
`api_keys.<name>`, then reload the board. Keep them out of anything you publish:
`config.json` holds them in plain text. `config.json.example` has placeholder
values for `tfl` and `national_rail`; the board sends them as they are, so
replace them with real values or delete those lines.

| Service | Key | Needed by |
| --- | --- | --- |
| OpenWeather | `api_keys.openweather`, required | `weather` |
| TfL | `api_keys.tfl`, optional | `bus`, `tube_status`, `tube_station` |
| National Rail | `api_keys.national_rail`, required | `uk_train_status`, `uk_train_station` |
| TheSportsDB | none; uses the free public key | `football` |
| GitHub | none; reads the public contributions page | `github_grid` |
| Yahoo Finance | none; reads the unofficial public chart endpoint | `stock_chart`, `stock_list` |

### OpenWeather

1. Create a free account at [openweathermap.org](https://openweathermap.org) and
   verify your email.
2. The key is in the welcome email and on the **API keys** page of your account.
3. Put it in `config.json` as `api_keys.openweather`.

A new key can take up to 2 hours to activate. Until it does, the console shows
`weather_<location>: HTTP 401` and the panel shows "NO WEATHER DATA". The free
plan allows 60 calls a minute, and the app makes about 144 a day.

### TfL

Register at [api-portal.tfl.gov.uk](https://api-portal.tfl.gov.uk/) and subscribe
to the "500 Requests per min" product. The apps work without a key, but a key
raises the rate limit.

### National Rail

Create a free account at [raildata.org.uk](https://raildata.org.uk), subscribe to
the "Live Departure Board" product and use its consumer key (the secret is not
needed).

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
