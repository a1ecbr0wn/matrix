# Matrix display

A weather and transport ticker for a 64x32 RGB LED panel, run by an Adafruit Matrix Portal S3 with CircuitPython.

## Weather API key

The weather app needs an OpenWeather key.

1. Create a free account at [openweathermap.org](https://openweathermap.org) and verify your email.
2. The key is in the welcome email and on the **API keys** page of your account.
3. Put it in `config.json` on the board as `api_keys.openweather`, then reload the board.

A new key can take up to 2 hours to activate. Until it does, the console shows `weather_<location>: HTTP 401` and the panel shows "NO WEATHER DATA". The free plan allows 60 calls a minute, and the app makes about 144 a day.

## Debugging on the board

The board prints tracebacks and anything the code `print`s to its serial console. Read it from the Mac the board is plugged into.

1. Find the board's port: `ls /dev/cu.usb*`. It looks like `/dev/cu.usbmodem84722EB801061`.
2. Open the console: `screen /dev/cu.usbmodem84722EB801061 115200`. Use the full path; `screen` treats a path that does not exist as a program to run and fails with `Cannot exec`.
3. Press Ctrl-D in the window to soft-reload the board and see the output from the start of `code.py`. Saving any file on the `CIRCUITPY` drive also reloads it, and the Reset button restarts it.
4. Exit with Ctrl-A, then K, then `y`. Exit before unplugging the board, or the port stays busy.

If the board reports `Too many display busses`, press Reset once.

### Edit and test

Edit the file in the repository, copy it to the drive, and watch the console:

```
cp matrix_apps/hardware/renderer.py /Volumes/CIRCUITPY/matrix_apps/hardware/
fd -H -t f '^\._' /Volumes/CIRCUITPY -X rm -f
```

The second command removes the `._*` files macOS leaves on the drive; the board does not use them.

## Brightness

Set `display.brightness` in `config.json` to dim the panel, from `0.0` (dark) to `1.0` (full, the default):

```json
"display": {"brightness": 0.5}
```

Every colour is multiplied by this number before it is sent to the panel. The panel has only 64 levels a channel, so at low values the dimmest shades merge: the GitHub grid's five greens are clearly distinct at `1.0` but not at `0.25`. A value outside 0.0 to 1.0 stops the board at startup with an error naming it.

## Night mode

Between a start and an end time the panel shows only the clock, at a brightness of its own:

```json
"display": {"brightness": 1.0, "night": {"start": "22:30", "end": "07:00", "brightness": 0.2}}
```

The times are 24 hour `HH:MM` in the local clock's timezone, and the window wraps past midnight. The night `brightness` replaces `display.brightness` while it lasts. No app is drawn, not even a full screen one, but the apps keep fetching and cycling, so fresh data shows when the window ends. Leave `night` out for no night mode; a start equal to the end is an empty window. The off window (`off_start_hour`, `off_end_hour`) still blanks the panel and wins if both apply. A malformed `night` entry stops the board at startup with an error naming it.

## Panel colour order

Some panels show the red, green and blue channels they are sent in a different order, so every colour looks wrong. Set `display.color_mode` in `config.json` to correct it, then reload the board:

```json
"display": {"color_mode": "BRG"}
```

The default is `"RGB"`, which changes nothing. The other values are `RBG`, `GRB`, `GBR`, `BRG` and `BGR`. A value that is not one of these stops the board at startup with an error naming it.

To choose the value, look at a colour the code sends as pure red, such as the bus icon, and note what the panel shows. Then do the same for green and blue. If red shows as blue, green as red and blue as green, the value is `BRG`: the letters are what the panel shows for the channels the code sends as red, green and blue, in that order. The panel in use needs `BRG`.
