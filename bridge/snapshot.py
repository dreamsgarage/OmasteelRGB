"""Persistence of the last profile this plugin applied.

The KLC is write-only: Linux cannot read the per-key map back out of the
controller. So "restore" can only ever restore a profile *this plugin* wrote.
If none exists, callers must say so plainly rather than inventing a colour -
the profile saved from Windows is gone the moment the first map is applied.
The same holds for the Apex 3 and the look it stores.

One snapshot per kind of keyboard: a profile names the keys or zones of one
layout and must never be sent to another. The KLC keeps the original file
name, so an existing install needs no migration.
"""

import json
import os
import tempfile

STATE_DIR = os.path.join(
    os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
    "omarchy", "steelseries-keyboard",
)
SNAPSHOT_PATH = os.path.join(STATE_DIR, "snapshot.json")

SCHEMA_VERSION = 1

# File name per keyboard kind. Anything not listed here is the KLC, so a kind
# can never be turned into a path.
KIND_FILES = {"apex3": "snapshot-apex3.json", "apex3tkl": "snapshot-apex3tkl.json"}


def path(kind=None):
    if kind in KIND_FILES:
        return os.path.join(STATE_DIR, KIND_FILES[kind])
    return SNAPSHOT_PATH


def exists(kind=None):
    return os.path.isfile(path(kind))


def load(kind=None):
    """The stored profile, or None if this plugin has never written one."""
    if not exists(kind):
        return None
    try:
        with open(path(kind), "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("profile"), dict):
        return None
    for field in ("groups", "keys"):
        layer = doc["profile"].get(field)
        if layer is not None and not isinstance(layer, dict):
            return None
    return doc


def save(profile, device_id=None, kind=None):
    """Write the full profile atomically, so a crash cannot leave a half file."""
    target = path(kind)
    doc = {
        "schemaVersion": SCHEMA_VERSION,
        "device": device_id,
        "profile": profile,
    }
    os.makedirs(STATE_DIR, exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".snapshot-", suffix=".json")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return target


def clear(kind=None):
    try:
        os.unlink(path(kind))
        return True
    except OSError:
        return False


# -- settings ------------------------------------------------------------------
#
# Small, user-set preferences that must outlive the shell: the model override
# and, with two keyboards connected, which one the panel drives. Separate from
# the snapshot so clearing one never loses the other. Paths are computed at
# call time so tests can redirect STATE_DIR.

def settings_path():
    return os.path.join(STATE_DIR, "settings.json")


def load_settings():
    try:
        with open(settings_path(), "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict):
        return {}
    for field in ("model", "device"):
        if field in doc and not isinstance(doc[field], str):
            doc.pop(field)  # a hand-edited value that would break every command
    return doc


def save_settings(doc):
    os.makedirs(STATE_DIR, exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".settings-", suffix=".json")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, settings_path())
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return settings_path()
