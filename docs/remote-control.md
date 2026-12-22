---
layout: docs
title: "Remote control | matrix"
---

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
| `POST /v1/config/validate` | Check a configuration without saving it |
| `PUT /v1/config` | Replace the whole configuration: it is checked first, saved with the old one kept as `config.json.bak`, and the board reloads |
| `PUT /v1/claude-usage` | Show `{"five_hour": 23, "seven_day": 41}` in the `claude_usage` app: percentages of 0 or more, or `null`. Answers `{"shown": false}` when there is no such app. Kept in memory only |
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

`matrixctl` is the command-line tool for this API, and it also updates the board
and itself. Installing it, its commands and how the board updates are in the
[CLI documentation](cli).
