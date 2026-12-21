# Matrix display

## Background

I had a [Tidbyt](https://tidbyt.com/) and it was brilliant, but eventually in
2026 it died.  Whether that was to do with the [acqui-hire](https://modal.com/blog/tidbyt-is-joining-modal)
or just a coincidence, I don't know, but after no response from their support
email for many months I realised that the general view online is that the
existing customers had been abandoned.  So I decided to rebuild it myself.

After a bit of debugging I realised that the screen was fine but the board was
unresponsive.  The board is just a 64x32 HUB-75 and so I replaced the board with
an [Adafruit Matrix Portal S3](https://www.adafruit.com/product/5778).  I chose the
S3 over the M4 model as it has more memory for apps.  It runs CircuitPython so
creating a Tidbyt style display is easy.

The code here is what I have running on my matrix, it is open source, so I am
happy for you to clone it and reuse for your needs, or send me a PR with other
apps that you want to share.

**To put it on a board, see [install.md](docs/install.md)** (firmware, libraries,
copying the code, reading the console with `screen`).

The top of the panel always shows the local clock. Below it, and beside it in
the icon area, the display cycles through the apps you list in `config.json`,
one after another.

## Configuration

Settings live in `settings.toml` (the Wi-Fi name and password) and `config.json`
(everything else) on the board's `CIRCUITPY` drive. Every option, the timezone
names, the settings every app accepts and how to get an API key are in the
[configuration documentation](docs/configuration.md).

## Apps

The apps the display can show (clocks, weather, buses, Underground and National
Rail trains, football, countdowns, a WiFi QR code and a GitHub contributions
grid), and the options of each, are in the [apps documentation](docs/apps.md).

## Remote control

<<<<<<< HEAD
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
=======
The board can serve an HTTP API for reading its status, log and configuration,
changing the configuration and updating it, and `matrixctl` is the command-line
tool for it. See the [remote control documentation](docs/remote-control.md).
>>>>>>> 631386a (docs: Documentation for the matrix project)
