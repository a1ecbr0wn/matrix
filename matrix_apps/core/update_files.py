import binascii
import hashlib

from recovery import (
    BOOTS,
    INSTALLING,
    MAX_BOOTS,
    NEW_FILES,
    PENDING,
    PREVIOUS,
    REJECTED,
    STAGING,
    VERSION,
    begin_boot,
    exists,
    is_pending,
    makedirs,
    move,
    read_text,
    remove_file,
    remove_tree,
    roll_back,
    sync,
    write_text,
)

# Re-exported so the rest of the board code, and the tests, reach every update file operation through this module.
__all__ = [
    "BOOTS",
    "CHUNK",
    "INSTALLING",
    "MAX_BOOTS",
    "NEW_FILES",
    "PENDING",
    "PREVIOUS",
    "REJECTED",
    "STAGING",
    "VERSION",
    "begin_boot",
    "confirm",
    "exists",
    "install",
    "is_pending",
    "makedirs",
    "read_text",
    "remove_file",
    "remove_tree",
    "roll_back",
    "sha256_of_file",
    "write_text",
]

CHUNK = 1024


def sha256_of_file(root, path):
    """The lowercase hex SHA-256 of a file, read in chunks, or None if it is not there."""
    digest = hashlib.new("sha256")
    try:
        with open(f"{root}/{path}", "rb") as f:
            while True:
                chunk = f.read(CHUNK)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError:
        return None
    return binascii.hexlify(digest.digest()).decode()


def install(root, tag, entries):
    """Put the staged files of release tag in place, keeping the files they replace, and mark the release pending.

    entries are the manifest entries whose files are in STAGING. Each file it replaces is moved to PREVIOUS first.
    The files that were not there before, and VERSION if the board had none, are listed so roll_back can remove
    them. The marks (the pending tag, a boot count of 0, the new-file list and INSTALLING) are written and synced
    before anything moves, and INSTALLING is removed only when every file is in place, so a power cut part way is
    undone by the next boot (see begin_boot) and the release cannot be confirmed half installed. If an OSError stops
    the install, roll_back puts everything back (the next boot does, if that fails too) and the OSError is raised
    again.
    """
    try:
        remove_tree(root, PREVIOUS)
        paths = [entry["path"] for entry in entries]
        new_files = [path for path in paths if not exists(root, path)]
        if not exists(root, VERSION):
            new_files.append(VERSION)
        write_text(root, NEW_FILES, "\n".join(new_files))
        write_text(root, BOOTS, "0")
        write_text(root, PENDING, tag)
        write_text(root, INSTALLING, "")
        sync()
        for path in paths:
            if exists(root, path):
                move(root, path, f"{PREVIOUS}/{path}")
            move(root, f"{STAGING}/{path}", path)
        if exists(root, VERSION):
            move(root, VERSION, f"{PREVIOUS}/{VERSION}")
        write_text(root, VERSION, tag)
        sync()
    except OSError:
        try:
            roll_back(root, reject=False)
        except OSError:
            pass  # the marks are still there, so the next boot finishes the rollback
        raise
    remove_file(root, INSTALLING)
    remove_tree(root, STAGING)
    sync()


def confirm(root):
    """The pending release has started and shown it works: clear the pending state and STAGING. PREVIOUS is kept.

    Returns False and changes nothing while an install is unfinished (INSTALLING exists), True otherwise.
    """
    if exists(root, INSTALLING):
        return False
    for path in (PENDING, BOOTS, NEW_FILES):
        remove_file(root, path)
    remove_tree(root, STAGING)
    return True
