#!/usr/bin/env python3
"""Write the manifest of the board code in a release, for the board's self-update.

    python scripts/build_manifest.py v0.2.0 --output manifest.json

The manifest lists code.py, boot.py and every file of the matrix_apps package except the top-level simulator
directory, skipping hidden files and __pycache__ directories. Each entry carries its path, SHA-256 and size, in path
order. The board downloads the files themselves from the repository at the release tag and installs only files that
hash to the manifest value. config.json, settings.toml, lib/, fonts/ and sd/ belong to the owner and are never listed.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
# The oldest CircuitPython the board code runs on; the board refuses a release that asks for a newer one.
CIRCUITPYTHON_REQUIREMENT = ">=10.3"
ENTRY_POINTS = ("boot.py", "code.py")
PACKAGE = "matrix_apps"
SKIPPED_DIRECTORIES = {"__pycache__"}
SIMULATOR = f"{PACKAGE}/simulator"
_VERSION = re.compile(r"v\d+\.\d+\.\d+")


def _is_board_file(path):
    """Whether a path, relative to the repository root, is code for the board.

    Returns False for anything under the top-level matrix_apps/simulator directory (a nested directory of the same
    name is kept), for any path with a __pycache__ component, and for anything whose own name or a parent directory's
    name starts with a dot: .DS_Store, an editor swap file, a macOS resource fork or a cache directory. A clean
    checkout never holds these, but a working tree can.
    """
    if path.as_posix().startswith(f"{SIMULATOR}/") or SKIPPED_DIRECTORIES & set(path.parts):
        return False
    return not any(part.startswith(".") for part in path.parts)


def board_files(root):
    """The paths, relative to root with forward slashes and sorted, of the files the board runs.

    Raises FileNotFoundError naming an entry point or the package directory that is missing, and ValueError naming a
    symbolic link (an entry point, or a file under matrix_apps), because the board downloads the link's text, not the
    file it points to, so the hash would not match.
    """
    root = Path(root)
    for entry in ENTRY_POINTS:
        if (root / entry).is_symlink():
            raise ValueError(f"{entry} is a symbolic link")
        if not (root / entry).is_file():
            raise FileNotFoundError(f"{entry} is missing from {root}")
    if not (root / PACKAGE).is_dir():
        raise FileNotFoundError(f"{PACKAGE} is missing from {root}")
    paths = list(ENTRY_POINTS)
    for path in (root / PACKAGE).rglob("*"):
        relative = path.relative_to(root)
        if not _is_board_file(relative):
            continue
        if path.is_symlink():
            raise ValueError(f"{relative.as_posix()} is a symbolic link")
        if path.is_file():
            paths.append(relative.as_posix())
    return sorted(paths)


def build_manifest(root, version):
    """The manifest dict for the tree at root as release `version`, a tag such as v0.2.0.

    The dict has the keys "version", "circuitpython" (the minimum CircuitPython version) and "files", a list of
    {"path", "sha256", "size"} dicts in the order board_files returns them.

    Raises ValueError if version is not of the form vMAJOR.MINOR.PATCH, or from board_files for a symbolic link.
    Raises FileNotFoundError from board_files for a missing entry point, and OSError if a file cannot be read.
    """
    if not _VERSION.fullmatch(version):
        raise ValueError(f"version must look like v0.2.0, not {version!r}")
    root = Path(root)
    files = []
    for path in board_files(root):
        data = (root / path).read_bytes()
        files.append({"path": path, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)})
    return {"version": version, "circuitpython": CIRCUITPYTHON_REQUIREMENT, "files": files}


def main(argv=None):
    """Write the manifest for a release to --output and return the exit status.

    Args:
        argv: The command-line arguments without the program name; defaults to sys.argv[1:].

    Returns:
        0 when the manifest is written. 2 when the version is malformed, the tree cannot be read (including a
        symbolic link or a missing entry point), or the output path cannot be written. Argument errors exit via
        argparse with status 2 instead of returning.
    """
    parser = argparse.ArgumentParser(description="Write the board's release manifest.")
    parser.add_argument("version", help="the release tag, such as v0.2.0")
    parser.add_argument("--root", default=str(REPO_ROOT), help="the repository root (default: this repository)")
    parser.add_argument(
        "--output", default="manifest.json", help="where to write the manifest (default: manifest.json)"
    )
    args = parser.parse_args(argv)
    try:
        manifest = build_manifest(args.root, args.version)
    except (ValueError, OSError) as error:
        print(f"build_manifest: {error}", file=sys.stderr)
        return 2
    try:
        Path(args.output).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    except OSError as error:
        print(f"build_manifest: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
