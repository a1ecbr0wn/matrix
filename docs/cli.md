---
layout: docs
title: "CLI | matrix"
---

## `matrixctl`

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

`matrixctl` is a command-line tool for the board's [remote control
API](remote-control). It needs the board's URL and token, from `--url`, `MATRIXCTL_URL`
and `MATRIXCTL_TOKEN`, or from `~/.config/matrixctl/config.toml` (under `%USERPROFILE%`
on Windows) with `url`, `token` or `token_cmd` (a command that prints the token,
run with `sh -c`, or `cmd /C` on Windows). `config edit` opens `$VISUAL`, else
`$EDITOR`, else a default editor for the platform (`notepad` on Windows). With no
URL it browses for a board and uses the only one it finds. On macOS the terminal
needs Local Network permission (System Settings, Privacy & Security) for discovery
and for reaching the board.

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
matrixctl app add weather --name paris location=Paris,FR
matrixctl app move paris --after london
matrixctl app remove paris
matrixctl config pull file.json    # write the configuration to a file
matrixctl log show
matrixctl log follow               # carries on across reloads
matrixctl reload
matrixctl reboot                   # a full reset, so boot.py runs again
matrixctl update check             # look for a newer release
matrixctl update apply             # install the latest release now
matrixctl update cli               # update matrixctl itself to the latest release
matrixctl update cli v0.5.0        # install exactly that release, newer or older
matrixctl claude-usage             # send the Claude usage to the board, once
matrixctl claude-usage install     # send it every five minutes
matrixctl claude-usage remove      # stop sending it
matrixctl version                  # this tool's version and the board's
```

Every command takes `--json` for scripts. `config set`, `edit`, `push` and the
`app` commands check the new configuration with the board before saving, then
wait for the board to come back, so a bad value is refused and nothing changes.
Give each app entry a `name` (letters, digits and `-`) so that commands refer to
it by name; `matrixctl app name <index> <name>` names an existing one.

## Claude usage

`matrixctl claude-usage` supplies the [`claude_usage` app](apps#claude_usage). It
runs Claude Code's `/usage` command, sends the two percentages to the board and
prints them. It needs [Claude Code](https://claude.com/claude-code) installed and
signed in to a Claude subscription; no session has to be open. Claude Code uses
its own sign-in, which `matrixctl` never reads, and `/usage` calls no model, so
it costs nothing.

`matrixctl claude-usage install` adds a background job that does this every five
minutes, on macOS (a launch agent) or Linux (a systemd user timer), and `remove`
takes it away. Run `install` again to change it, or if `claude` or `matrixctl`
moves. The job:

- reads the token from the settings file, so `token` or `token_cmd` must be set
  there; `MATRIXCTL_TOKEN` is not enough;
- keeps the `PATH` and the place of `claude` that were in use when it was
  installed (`--claude <path>` names another `claude`);
- writes its errors to `~/Library/Logs/matrixctl-claude-usage.log` on macOS, and
  to the journal on Linux (`journalctl --user -u matrixctl-claude-usage`);
- runs only while you are logged in, unless on Linux you turn on lingering with
  `loginctl enable-linger`.

The job finds the board as every command does. Put `url` in the settings file to
name it: the job reads the file at every run, so a change needs no new `install`.
With no `url` it searches the local network each time, which works while there is
exactly one board to find. A `--url` or `MATRIXCTL_URL` given to `install` is
saved in the job and used before either, until `install` is run again:

```sh
matrixctl --url http://matrix-display.local:5000 claude-usage install
```

If the board is off or out of reach, that run fails and the next one tries again
five minutes later. The board shows the numbers from the first run after it is
back.

Claude Code writes `/usage` for people to read, so a new version of it may change
the wording. `matrixctl` then reports an error and sends nothing.

## Updating the board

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

```text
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

While a release downloads and installs, the panel shows `UPDATING`, then goes
blank (brightness 0) from the first write to the flash until the board restarts,
because writing the flash disturbs the panel's scan. If the install fails the
panel is shown again. Every start-up, including the restart after an update,
shows `MATRIX` over the release the board runs, or `dev` when it has no
`VERSION` file, until the first frame is drawn. The splash is dimmed to the
lower of `display.brightness` and the night brightness, because the time is not
known that early; a start-up inside the display-off window therefore lights the
splash until the first frame turns the panel off.

An install replaces the changed files, keeping the old ones under `/previous`,
writes the new tag to `VERSION` and restarts. The new release then has to run:
if it fails to start twice, the third power-up puts the old release back and
that tag is never tried again. A release that crashes leaves the board blank
and not answering, and it does not restart itself, so you have to unplug and
replug it twice to get the old release back. A release that is still running
after a minute with Wi-Fi up confirms itself. If the board is stopped part-way
through an install, the next power-up puts the old files back.

No update happens, and `matrixctl update` answers `409`, while:

- `update.enabled` is `false`;
- the drive is writable from a computer (`usb_edit`; see [Editing over
  USB](install#editing-over-usb)), because the
  board cannot write then;
- a release has been installed but has not confirmed itself yet;
- the board has no `VERSION` file (a development board), except through
  `matrixctl update apply`.

`matrixctl update check` makes the board look now and report what it found.
`matrixctl update apply` installs the latest release now, whatever the time.

If a release breaks the board so badly that rollback does not help, make the
drive writable (see [Editing over
USB](install#editing-over-usb)) and copy the files of
an earlier release over it, as in [install](install).
