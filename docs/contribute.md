---
layout: docs
title: "Contribute | matrix"
---

## Contribute

Pull requests and issues are welcome on
[GitHub](https://github.com/a1ecbr0wn/matrix). To write an app, start with
[Create an app](create-an-app).

### Repository layout

- `boot.py`, `code.py` and `recovery.py` are the entry points copied to the
  board's `CIRCUITPY` drive.
- `matrix_apps/` is the CircuitPython code that runs on the board:
  - `apps/` holds the display apps (clock, weather, trains and so on).
  - `core/` holds the logic that does not touch hardware: config, scheduling,
    scrolling, the updater's rules.
  - `hardware/` holds the code that talks to the panel, the network and the
    control API.
  - `simulator/` draws the display on a computer, for development.
- `cli/` is `matrixctl`, the Rust command-line tool that controls the board
  (`src/` and `tests/`).
- `core/` is `matrix-core`, the Rust library for the code that `matrixctl` will
  share with the mobile apps.
- `Cargo.toml` is the Cargo workspace that holds both.
- `tests/` holds the Python tests, run on a computer with `pytest`, and
  `tests/fixtures/` the sample API responses they use.
- `scripts/` holds the release manifest builder and the console log reader.
- `fonts/` holds the bitmap fonts.
- `install.sh` installs `matrixctl`; it is published as a release asset.
- `config.json.example` and `settings.toml.example` are templates for the
  board's configuration and secrets.
- `.github/workflows/` holds the build, test, tag and release workflows.
- `docs/` is this site.

### Building

Run these from the repository root. `cargo build --release` builds `matrixctl`
into `target/release/`, and `cargo install --path cli` installs it.
`cargo test --workspace` runs the Rust tests. The tests of the Python code are
run with `pytest`, after `pip install -r requirements-dev.txt`.

### Commit messages

Use [conventional commit](https://www.conventionalcommits.org) prefixes such as
`feat:`, `fix:`, `doc:`, `perf:`, `refactor:`, `style:`, `test:`, `revert:` and
`build:`. The release changelog is generated from them, grouped by prefix (any
other message goes under "Misc"), and the next version number is worked out from
them when a release is made without naming one.

### Releases

Releases are made from the repository's **Actions** tab by running **Tag a
release**. Leave the version blank to have it worked out from the commits since
the last tag, or give one such as `v0.6.0`. The workflow sets the version in
the root `Cargo.toml`, which every crate in the workspace takes its version
from, then commits and tags with a GPG signature, and starts the release
workflow.

The release workflow checks the Python code (lint, format and tests) and the
Rust formatting, then builds and tests `matrixctl` for Linux (x86_64 and
arm64), macOS (x86_64 and arm64) and Windows (x86_64). It creates a GitHub
Release with these files:

- the `matrixctl` archive for each platform, with SHA-256 and MD5 checksums;
- `install.sh`, the installer for Linux and macOS;
- `manifest.json`, listing the board code in the release with a SHA-256 and
  size for each file, which is built by `scripts/build_manifest.py`;
- the changelog, generated from the commit messages by `git-cliff`.

Finally it runs the published `install.sh` on Linux and macOS and checks that it
installs the release that was just made.

A board that has self-update turned on takes the release from the manifest at
its next update, and `matrixctl update cli` updates the command-line tool.
