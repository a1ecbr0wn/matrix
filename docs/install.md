---
layout: docs
title: "Installation | matrix"
---

## Installing on a Matrix Portal S3

How to put this code on an Adafruit Matrix Portal S3 driving a 64x32 HUB75 RGB
panel. For what the apps do and how to configure them, see
[apps](apps) and [configuration](configuration).

You need:

- an Adafruit Matrix Portal S3 with the panel plugged into it and powered,
- a data-capable USB-C cable,
- a computer (the commands below are for macOS or Linux),
- a 2.4 GHz Wi-Fi network (the ESP32-S3 does not do 5 GHz).

### 1. Put CircuitPython on the board

The code runs on CircuitPython 10 (developed against 10.3.1). Use the build for
the Matrix Portal **S3**, not the M4:
[circuitpython.org/board/adafruit_matrixportal_s3](https://circuitpython.org/board/adafruit_matrixportal_s3/).

1. Download the latest stable `.uf2` from that page.
2. Double-tap the Reset button. A drive called `MATRXS3BOOT` appears.
3. Copy the `.uf2` onto it. The board restarts and a drive called `CIRCUITPY`
   appears. Everything below is copied onto `CIRCUITPY`.

If no `MATRXS3BOOT` drive ever appears, the board has no UF2 bootloader (a new
board can lack one). Adafruit's [Factory Reset
page](https://learn.adafruit.com/adafruit-matrixportal-s3/factory-reset) has the
bootloader `.bin` and the steps to flash it with the [WebSerial
ESPTool](https://adafruit.github.io/Adafruit_WebSerial_ESPTool/) in Chrome or
Edge. Flashing it erases the board.

### 2. Install the libraries

CircuitPython has only the basics; the networking, display and time helpers are
libraries from Adafruit's bundle.

1. Download the **Adafruit CircuitPython Library Bundle** for your CircuitPython
   major version (10.x) from
   [circuitpython.org/libraries](https://circuitpython.org/libraries). The
   bundle versions must match the firmware's major version.
2. Unzip it. Create a `lib` folder on `CIRCUITPY` if there is none.
3. Copy these from the bundle's `lib` folder into `CIRCUITPY/lib`. Each is a
   folder or a single `.mpy` file; copy whichever the bundle has.

| Library | Used for |
| --- | --- |
| `adafruit_bitmap_font` | loading the `.bdf` fonts |
| `adafruit_display_text` | drawing text |
| `adafruit_requests` | HTTP requests to the app APIs |
| `adafruit_connection_manager` | sockets and TLS for `adafruit_requests` |
| `adafruit_ntp` | setting the clock from the network |
| `adafruit_httpserver` | the control API |
| `adafruit_datetime` | dates and times (CircuitPython has no `datetime`) |
| `adafruit_miniqr` | the QR code of the `wifi_qr` app; only if you use that app |

Alternatively, install them with [`circup`](https://github.com/adafruit/circup)
(`pip install circup`, then `circup install adafruit_bitmap_font
adafruit_display_text adafruit_requests adafruit_connection_manager adafruit_ntp
adafruit_httpserver adafruit_datetime` with the board plugged in; add
`adafruit_miniqr` if you use the `wifi_qr` app).

The display itself is driven by modules built into CircuitPython (`rgbmatrix`,
`framebufferio`, `displayio`), so no display library is needed. Timezones and
daylight saving are in `matrix_apps/core/clock.py`, so no timezone library is
needed either.

### 3. Copy the code

From a checkout of this repository, copy these onto `CIRCUITPY`:

- `code.py` and `boot.py` (`boot.py` lets the board save its own configuration
  and makes the drive read-only to your computer; see [Editing over
  USB](#editing-over-usb) before you copy it)
- the `matrix_apps` folder: only the `core`, `apps` and `hardware` folders and
  `matrix_apps/__init__.py`. Leave out `simulator` (it needs pygame and does not
  run on the board), `tests` and every `__pycache__`.
- `recovery.py`: `boot.py` imports it to count the boots of a new release and
  to put the old one back if the new one does not start. No update installs it,
  so it must be copied by hand. Without it the board still starts, but a bad
  release cannot be rolled back.
- the `fonts` folder (`3x5.bdf` and `5x7.bdf`).

```sh
cp code.py boot.py recovery.py /Volumes/CIRCUITPY/
cp -R fonts /Volumes/CIRCUITPY/
mkdir -p /Volumes/CIRCUITPY/matrix_apps
cp matrix_apps/__init__.py /Volumes/CIRCUITPY/matrix_apps/
cp -R matrix_apps/core matrix_apps/apps matrix_apps/hardware /Volumes/CIRCUITPY/matrix_apps/
find /Volumes/CIRCUITPY/matrix_apps -name __pycache__ -prune -exec rm -rf {} +
```

On Linux the drive is under `/media/<you>/CIRCUITPY` or
`/run/media/<you>/CIRCUITPY`.

macOS leaves `._*` files on the drive. The board ignores them, but you can
remove them with `fd -H -t f '^\._' /Volumes/CIRCUITPY -X rm -f` (or `find
/Volumes/CIRCUITPY -name '._*' -delete`).

### 4. Configure

Two files go in the root of `CIRCUITPY`.

**`settings.toml`**: the Wi-Fi credentials. Copy `settings.toml.example` and
edit it:

```toml
CIRCUITPY_WIFI_SSID = "your-wifi-name"
CIRCUITPY_WIFI_PASSWORD = "your-wifi-password"
```

**`config.json`**: copy `config.json.example`, then set the local clock, the
display options and the apps you want. Every key is described in
<<<<<<< HEAD:INSTALL.md
[README.md](README.md#configuration). Keys for the services:

- OpenWeather (weather app): `api_keys.openweather`, required for that app |
  Free account at [openweathermap.org](https://openweathermap.org); a new key
  takes up to 2 hours to work
- TfL (bus, tube apps): `api_keys.tfl`, optional |
  [api-portal.tfl.gov.uk](https://api-portal.tfl.gov.uk/), the "500 Requests per
  min" product
- National Rail (uk_train_status and uk_train_station apps):
  `api_keys.national_rail`, required for those apps |
  Free account at [raildata.org.uk](https://raildata.org.uk); subscribe to the
  "Live Departure Board" product and use its consumer key (the secret is not
  needed)
- TheSportsDB (football app): none | uses the free public key
- GitHub (github_grid app): none | reads the public contributions page
- Yahoo Finance (stock_chart and stock_list apps): none | reads Yahoo's public
  chart endpoint, which is unofficial and can change without notice
=======
[configuration](configuration). The apps that call a service need a key for it;
see [API keys](configuration#api-keys) to get them.
>>>>>>> 631386a (docs: Documentation for the matrix project):docs/install.md

`config.json.example` has placeholder values for `control_api.token`,
`api_keys.tfl` and `api_keys.national_rail`. The board sends them as they are,
so replace them with real values or delete those lines. Its `wifi_qr` entry is
a placeholder too: put your guest network's name and password in it, or delete
the entry, or the panel shows a code for a network that does not exist.

`control_api.token` is the password for the remote control API (see
[remote control](remote-control)): a random string of at least 16
characters, for example `openssl rand -hex 24`. Without it the API stays off.

Do not publish `config.json` or `settings.toml`: they hold your keys and Wi-Fi
password.

### 5. Run it

Saving a file on `CIRCUITPY` restarts the board and runs `code.py`. Press Reset
to restart it by hand. The panel should show the clock first, then cycle through
your apps. Open the console (next section) to see what it is doing: start-up
prints the display settings, the Wi-Fi address and the NTP sync, then one line
per fetch such as `weather_London,UK: ok`.

### Watching the console with `screen`

The board prints startup messages, a log line for each fetch result and any
traceback to its USB serial console.

1. Find the port with the board plugged in: `ls /dev/cu.usb*` on macOS (it looks
   like `/dev/cu.usbmodem84722EB801061`) or `ls /dev/ttyACM*` on Linux.
   CircuitPython offers more than one serial port on some builds; the
   lowest-numbered is the console.
2. Open it: `screen /dev/cu.usbmodem84722EB801061 115200`. Give the full path,
   because `screen` treats a name that is not a device as a program to run and
   fails with `Cannot exec`.
3. Press Ctrl-D in the window to soft-reload the board and see the output from
   the start of `code.py`. Press any key first if the window says "Press any key
   to enter the REPL".
4. To leave, press Ctrl-A, then K, then `y`. Quitting this way matters: `screen`
   keeps the port open if you just close the terminal, and the next `screen` (or
   any tool) then fails with `Resource busy`. Ctrl-A then D only detaches it, so
   the port stays busy.

Lines look like this (the number is seconds since the board started):

```text
[2991] football_134241: ok
[3154] render: 1.0 frames/s; per frame, update 120 ms, tick 4 ms,
       render 300 ms (of which refresh 250 ms)
```

Useful ones: `HTTP 401` means a bad or not-yet-active key, `OSError ...
MBEDTLS_ERR_X509` means a TLS certificate problem, and `render:` (every 30
seconds) shows the frame rate. A traceback at start-up usually means a missing
library or a bad `config.json` value; the error names the setting.

### Logging the console to a file

`screen` shows the console only while it is open, and only to you. To keep a
record that survives resets and crashes, and that you or another tool can
`tail`, run the logger from a checkout (it needs `pyserial` from
`requirements-dev.txt`; keep the log outside the repository, as it can hold
URLs and error text, and in a place only you can read; the logger creates it
readable by you alone):

```sh
.venv/bin/python scripts/console_log.py "$TMPDIR/matrix-console.log" &
tail -F "$TMPDIR/matrix-console.log"
```

Each line gets a timestamp. The board's window title, which says whether
`code.py` is running, done or crashed, is written as a `# status:` line when it
changes, and the logger writes `-- disconnected --` and reconnects by itself
when the board resets or is unplugged. The file rolls over at local midnight:
the day that has ended is kept as `matrix-console.log.YYYY-MM-DD`, and only the
last 5 days are kept (`--keep N` changes that). Use `tail -F`, which follows the
name through a roll; `tail -f` stays on the renamed file. The logger opens the
port exclusively, so a second logger fails to open it instead of sharing the
bytes, but `screen` does not take the same lock: close it first (see above) and
stop the logger (`kill %1`, or Ctrl-C if it runs in the foreground) before
opening `screen` again.

If the board reports `Too many display busses`, press Reset once.

### Updating later

A board that was installed from a release updates itself; see [Updating the
board](cli#updating-the-board). To get that started, write the release
you copied to `VERSION` in the root of `CIRCUITPY` (a file holding just the tag,
such as `v0.2.0`), or run `matrixctl update apply` once. A board without a
`VERSION` file is treated as a development board and never updates itself.

To change a file by hand, edit it in the repository, copy it over the same path
on `CIRCUITPY`, and watch the console. The board reloads when the copy finishes.

Once `boot.py` is on the board, the drive is read-only to your computer and the
copy fails. Make it writable first (set `usb_edit` to `true`, or hold UP at
power-up, or the other ways in [Editing over
USB](#editing-over-usb)), power-cycle the board, copy, then set
`usb_edit` back to `false` and power-cycle again. Change `config.json` itself
over the network with `matrixctl` instead.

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
- The serial console (see [Watching the console with `screen`](#watching-the-console-with-screen)):
  press a key to enter the REPL; the board holds the flash there, so
  `import os; os.remove("/boot.py")` removes the file, and a power cycle gives
  the drive back to the computer for good.

While the drive is writable from a computer the board cannot save, and `PUT
/v1/config` answers `409` with "the flash is read-only". Reading the status,
configuration and log works either way.

### Edit and test

Edit the file in the repository, copy it to the drive, and watch the console:

```sh
cp matrix_apps/hardware/renderer.py /Volumes/CIRCUITPY/matrix_apps/hardware/
fd -H -t f '^\._' /Volumes/CIRCUITPY -X rm -f
```

The second command removes the `._*` files macOS leaves on the drive; the board
does not use them.

### Troubleshooting

- Panel stays dark: Panel not powered (the USB port alone cannot drive it), or
  the display is inside its off window or night mode
- Colours wrong (red shows as blue, and so on): Set `display.color_mode`; see
  [configuration](configuration#panel-colour-order)
- `ImportError: no module named ...`: A library from step 2 is missing, or a
  `matrix_apps` folder was not copied
- `NO ... DATA` on an app: The fetch is failing; the console line for that app
  says why
- Copying to `CIRCUITPY` fails with a read-only error: `boot.py` has given the
  flash to the board; see [Editing over USB](#editing-over-usb)
- `PUT /v1/config` answers `409`: the drive is set up for editing from a
  computer (`usb_edit` is `true`, the button was held, or `config.json` could
  not be read at power-up); fix that and power-cycle the board
- Wi-Fi never connects: 5 GHz-only network, or a wrong SSID or password in
  `settings.toml`
- Splash shows `no wifi`, `no ip address` or `no internet` at the bottom: `no
  wifi` means the board cannot join the network, `no ip address` that it joined
  but has no address yet, and `no internet` that the clock could not be synced.
  The board retries Wi-Fi and the clock sync every 20 seconds until both work, so
  wait; if it stays, check the points above

### Developing without a board

`python -m matrix_apps.simulator path/to/config.json` runs the same code against
a pygame window with canned data. Install the development tools with `pip
install -r requirements-dev.txt` and run the tests with `pytest`.
