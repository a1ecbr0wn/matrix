---
layout: docs
title: "Security | matrix"
---

## Security

### Reporting a vulnerability

Only the latest release is supported. To report a vulnerability, raise an
advisory through [private vulnerability
reporting](https://github.com/a1ecbr0wn/matrix/security/advisories/new). For
anything that is not a vulnerability, [raise an
issue](https://github.com/a1ecbr0wn/matrix/issues/new).

Please do not include a real control token, API key or Wi-Fi password in a
report.

### What to know before you use it

- **The remote control API is for your local network.** It is plain HTTP, so the
  token travels in clear text. Reach it from elsewhere through a tunnel, not by
  opening the port to the internet. Without a token of at least 16 characters it
  does not start. See [remote control](remote-control).
- **Your secrets are stored in plain text.** `config.json` holds the control
  token and the API keys, and `settings.toml` holds the Wi-Fi password. Anyone
  who can read the `CIRCUITPY` drive can read them, so do not publish either
  file. The API never returns the token or the keys; it shows them as
  `"<hidden>"`.
- **A `wifi_qr` entry keeps the network password in `config.json`, and the panel
  shows the code to anyone who can see it.** Use it for a guest network.
- **Board updates are protected by HTTPS only.** The board checks each file it
  downloads against the SHA-256 in the release's `manifest.json`, and installs
  nothing unless all of them match, but the files are not signed. See [Updating
  the board](cli#updating-the-board).
- **`matrixctl update cli` and `install.sh` check a download against a checksum,
  and the archives are not signed.** A checksum catches a damaged download, not
  a changed release. See [the CLI](cli).
- **`matrixctl` needs the token.** Set it with `--url` and the `MATRIXCTL_TOKEN`
  variable, or keep it out of your shell history and files with `token_cmd` in
  `~/.config/matrixctl/config.toml`, which runs a command (a password manager,
  say) that prints the token.
- **The drive is read-only to your computer by default.** That is so the board
  can save its own configuration, not a protection, and anyone with physical
  access can make it writable; see [Editing over
  USB](install#editing-over-usb).
