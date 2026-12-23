---
layout: docs
title: "My matrix screen | matrix"
permalink: /
---

## Matrix display

### Background

I had a [Tidbyt](https://tidbyt.com/) and it was brilliant, but eventually in
2026 it died.  Whether that was to do with the [acqui-hire](https://modal.com/blog/tidbyt-is-joining-modal)
or just a coincidence, I don't know, but after no response from their support
email for many months I realised that the general view online is that the
existing customers had been abandoned.  So I decided to rebuild it myself.

After a bit of debugging I realised that the screen was fine but the board was
unresponsive.  The board is just a 64x32 HUB-75 and so I replaced the board with
an [Adafruit Matrix Portal S3](https://www.adafruit.com/product/5778).  I chose
the S3 over the M4 model as it has more memory for apps.  It runs CircuitPython
so creating a Tidbyt style display is easy.

The code here is what I have running on my matrix, it is open source, so I am
happy for you to clone it and reuse for your needs, or send me a PR with other
apps that you want to share.

![The matrix display in its wooden frame, showing the clock and the GitHub contributions app](img/matrix.webp)

**To put it on a board, see [the installation guide](install)** (firmware, libraries,
copying the code, reading the console with `screen`).

The top of the panel always shows the local clock. Below it, and beside it in
the icon area, the display cycles through the apps you list in `config.json`,
one after another.

### Configuration

Settings live in `settings.toml` (the Wi-Fi name and password) and `config.json`
(everything else) on the board's `CIRCUITPY` drive. Every option, the timezone
names, the settings every app accepts and how to get an API key are in the
[configuration documentation](configuration).

### Apps

The apps the display can show (clocks, weather, buses, Underground and National
Rail trains, football, countdowns, a WiFi QR code and a GitHub contributions
grid), and the options of each, are in the [apps documentation](apps).

### Remote control

The board can serve an HTTP API for reading its status, log and configuration,
changing the configuration and updating it, and `matrixctl` is the command-line
tool for it. See the [remote control documentation](remote-control).
