"""What QuickView remembers about folders: the recent ones and what they held."""

import json
import os
from pathlib import Path

from qv.desktop import config

MAX_RECENT = 8
# shortcut: one JSON file, rewritten per visit; a database if people keep more folders.
MAX_SNAPSHOTS = 100


def _file():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return Path(base) / "quickview/folders.json"


def _load():
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        return {"recent": list(data["recent"]), "seen": dict(data["seen"])}
    except (OSError, ValueError, TypeError, KeyError):
        return {"recent": [], "seen": {}}


def recent(current, settings):
    """Folders visited lately, other than the one on screen."""
    if settings["privacy_mode"] == "on" or settings["folder_history"] != "on":
        return []
    return [f for f in _load()["recent"]
            if f != current and os.path.isdir(f) and not config.sensitive(f, settings)][:5]


def visit(folder, entries, settings):
    """Record a visit. Return the other recent folders and what changed since the last one."""
    if (settings["privacy_mode"] == "on" or settings["folder_history"] != "on"
            or config.sensitive(folder, settings)):
        return [], None
    data = _load()
    now = {name: [size, mtime] for name, is_dir, size, mtime in entries
           if not config.sensitive(name, settings)}
    before = data["seen"].pop(folder, None)
    recent = [f for f in data["recent"] if f != folder and os.path.isdir(f)]
    data["recent"] = [folder, *recent][:MAX_RECENT]
    data["seen"][folder] = now
    for old in list(data["seen"])[:-MAX_SNAPSHOTS]:
        del data["seen"][old]
    try:
        _file().parent.mkdir(parents=True, exist_ok=True)
        partial = _file().with_suffix(".part")
        partial.write_text(json.dumps(data), encoding="utf-8")
        partial.chmod(0o600)
        os.replace(partial, _file())
    except OSError:
        pass  # Remembering is a convenience; the preview must not fail over it.
    changes = None
    if before is not None:
        changes = {
            "New": [n for n in now if n not in before],
            # A folder's own time moves with any child, so only its arrival or loss counts.
            "Changed": [n for n in now if n in before and now[n] != before[n] and now[n][0] is not None],
            "Removed": [n for n in before if n not in now],
        }
    return recent[:5], changes
