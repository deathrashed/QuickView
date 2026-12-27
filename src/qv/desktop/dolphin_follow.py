"""Follow one local Dolphin view. AT-SPI calls stay off QuickView's GUI thread."""
import json
import os
import re
import select
import sys
import threading
import time
from pathlib import Path
from urllib.parse import unquote


def desktop_accessibility(*, enable=False):
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Gio, GLib
    except (ImportError, ValueError) as exc:
        raise ValueError("Install PyGObject and AT-SPI to follow Dolphin.") from exc
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        target = ("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties")
        prop = ("org.a11y.Status", "IsEnabled")
        options = (None, Gio.DBusCallFlags.NONE, 1000, None)
        if enable:
            args = GLib.Variant("(ssv)", (*prop, GLib.Variant("b", True)))
            bus.call_sync(*target, "Set", args, *options)
        return bus.call_sync(*target, "Get", GLib.Variant("(ss)", prop), *options).unpack()[0]
    except GLib.Error as exc:
        raise ValueError("The desktop accessibility service is unavailable.") from exc


def restore_accessibility(settings, has_dolphin):
    """The accessibility switch resets at login. Flip it back for people who opted in."""
    if not (has_dolphin and settings["restore_accessibility"] == "on" and settings["follow_dolphin"] == "on"):
        return

    def run():
        try:
            desktop_accessibility(enable=True)
        except ValueError:
            pass  # The preview says so when it cannot follow.

    threading.Thread(target=run, daemon=True).start()


def adjacent(index, direction, columns, count, compact):
    step = columns if direction in ("up", "down") and not compact else 1
    target = index + (-step if direction in ("up", "left") else step)
    return target if 0 <= target < count else index


def selection(view):
    if view.get_n_selected_children() == 1:
        return view.get_selected_child(0)


def matches_folder(view, folder):
    uri = view.get_description().rpartition("file://")[2]
    if not uri.startswith("/"):
        return False
    seen = os.path.normpath(unquote(uri))
    if seen == folder:
        return True
    try:
        return os.path.realpath(seen) == os.path.realpath(folder)
    except OSError:
        return False


def find_view(atspi, folder, filename, origin=(), *, allow_moved=True):
    def lists(node, depth=0):
        if not node or depth > 14 or not node.get_state_set().contains(atspi.StateType.SHOWING):
            return
        role = node.get_role()
        if role == atspi.Role.LIST:
            if matches_folder(node, folder):
                child = selection(node)
                if child:
                    yield node, child.get_name()
            return
        if role not in (atspi.Role.MENU_BAR, atspi.Role.TOOL_BAR, atspi.Role.TREE, atspi.Role.TABLE):
            for child in node:
                yield from lists(child, depth + 1)

    candidates, moved = [], []
    for app in atspi.get_desktop(0):
        if not app or (app.get_name() or "").lower() != "dolphin":
            continue
        for frame in app:
            if frame and frame.get_role() == atspi.Role.FRAME:
                target = window_target(frame) if origin else None
                if target and target != origin:
                    continue
                for view, selected in lists(frame):
                    if selected != filename:
                        # Arrows can reach Dolphin while Space starts the preview.
                        if target:
                            moved.append((frame, view))
                        continue
                    if frame.get_state_set().contains(atspi.StateType.ACTIVE):
                        return frame, view
                    candidates.append((frame, view))
    matches = candidates or (moved if allow_moved else [])
    if len(matches) == 1:
        return matches[0]
    if origin and matches:
        return matches[0]
    return None


def describe(atspi):
    """What Dolphin showed when no view could be matched, for the log."""
    found = []

    def walk(node, depth=0):
        if not node or depth > 14:
            return
        role = node.get_role_name()
        if role in ("list", "table", "tree table"):
            showing = node.get_state_set().contains(atspi.StateType.SHOWING)
            found.append(f"{role} showing={showing} selected={node.get_n_selected_children()} "
                         f"{node.get_description()!r}")
            return
        for child in node:
            walk(child, depth + 1)

    try:
        for app in atspi.get_desktop(0):
            if app and (app.get_name() or "").lower() == "dolphin":
                for frame in app:
                    if frame:
                        found.append(f"window {window_target(frame)}")
                        walk(frame)
    except Exception as exc:  # A note for the log must not stop arrow navigation.
        found.append(f"could not look: {exc}")
    return "; ".join(found) or "no Dolphin in the accessibility tree"


def window_target(frame):
    if not hasattr(frame, "get_accessible_id"):
        return None
    window = re.fullmatch(r"(?:.*\.)?Dolphin#([1-9][0-9]*)", frame.get_accessible_id() or "")
    if window:
        return f"org.kde.dolphin-{frame.get_process_id()}", f"/dolphin/Dolphin_{window[1]}"


INTERFACE = "org.kde.dolphin.MainWindow"


def reveal(frame, path, *, origin=None):
    """Let Dolphin set its keyboard cursor and scroll the selection into view."""
    from gi.repository import Gio, GLib

    try:
        window = origin or window_target(frame)
        if not window:
            return False
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        target = (*window, INTERFACE)
        options = (None, Gio.DBusCallFlags.NO_AUTO_START, 350, None)
        uri = Path(path).as_uri()
        # openFiles could create a tab if the item disappeared from the view.
        visible, = bus.call_sync(*target, "isItemVisibleInAnyView", GLib.Variant("(s)", (uri,)), *options)
        if not visible:
            return False
        bus.call_sync(*target, "openFiles", GLib.Variant("(asb)", ([uri], False)), *options)
        return True
    except (AttributeError, GLib.Error):
        return False


def _dbus_active(window):
    """Query Dolphin's own D-Bus window state — reliable on Wayland when AT-SPI flickers."""
    if not window:
        return False
    try:
        from gi.repository import Gio

        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        active, = bus.call_sync(*window, INTERFACE, "isActiveWindow", None, None,
                                Gio.DBusCallFlags.NO_AUTO_START, 150, None)
        return bool(active)
    except Exception:
        return False


def _visual_target(atspi, view, index, direction, count):
    """Find the true visual neighbor in Details, Compact, or Icons Grid views."""
    try:
        cur = view.get_child_at_index(index).get_extents(atspi.CoordType.WINDOW)
    except Exception:
        cur = None
    if cur and cur.width > 0 and cur.height > 0:
        # Inspect nearby items with real on-screen extents.
        lo = max(0, index - 40)
        hi = min(count, index + 41)
        boxes = {}
        for i in range(lo, hi):
            try:
                e = view.get_child_at_index(i).get_extents(atspi.CoordType.WINDOW)
                if e.width > 0 and e.height > 0:
                    boxes[i] = e
            except Exception:
                continue
        row_tol = max(4, cur.height // 2)
        col_tol = max(4, cur.width // 2)
        same_row = [i for i, e in boxes.items() if abs(e.y - cur.y) <= row_tol]
        same_col = [i for i, e in boxes.items() if abs(e.x - cur.x) <= col_tol]
        # Icons grid: multiple items on the same horizontal row, advancing in x.
        if len(same_row) > 1 and (index + 1 in same_row or index - 1 in same_row):
            columns = len(same_row)
            return adjacent(index, direction, columns, count, False)
        # Details list or Compact vertical columns: consecutive items share x, advancing in y.
        if len(same_col) > 1 and (index + 1 in same_col or index - 1 in same_col):
            if direction in ("up", "down"):
                return adjacent(index, direction, 1, count, True)
            # Compact multi-column: jump to nearest item in adjacent x column if present.
            other_cols = (
                [i for i, e in boxes.items() if e.x < cur.x - col_tol]
                if direction == "left"
                else [i for i, e in boxes.items() if e.x > cur.x + col_tol]
            )
            if other_cols:
                nearest_x = max(boxes[i].x for i in other_cols) if direction == "left" else min(boxes[i].x for i in other_cols)
                col_items = [i for i in other_cols if abs(boxes[i].x - nearest_x) <= col_tol]
                return min(col_items, key=lambda i: abs(boxes[i].y - cur.y))
            return adjacent(index, direction, 1, count, True)
    # Fallback when extents are unavailable (e.g. offscreen or mock tests).
    first = view.get_child_at_index(0).get_extents(atspi.CoordType.WINDOW)
    second = view.get_child_at_index(1).get_extents(atspi.CoordType.WINDOW)
    return adjacent(index, direction, max(1, view.get_n_columns()), count, first.x == second.x)


def move(atspi, frame, view, item, direction, folder):
    index = item.get_index_in_parent()
    count = view.get_child_count()
    if not 0 <= index < count or count < 2:
        return
    target = _visual_target(atspi, view, index, direction, count)
    if target == index:
        return
    name = view.get_child_at_index(target).get_name()
    if not name or name in (".", "..") or "/" in name:
        return
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        return
    # Avoid D-Bus openFiles on directories so Dolphin highlights the folder instead of entering it.
    if not os.path.isdir(path) and reveal(frame, path):
        return
    if view.select_child(target) and view.is_child_selected(index):
        view.deselect_child(index)


def keep_above(focus_pid=0):
    """KWin ignores Qt's stay-on-top hint on Wayland. Set it on just this surface."""
    from gi.repository import Gio, GLib

    def call(path, interface, method, args=None):
        return bus.call_sync("org.kde.KWin", path, "org.kde.kwin." + interface, method,
                             args, None, Gio.DBusCallFlags.NO_AUTO_START, 500, None)

    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        with os.fdopen(os.memfd_create("quickview"), "wb") as script:
            script.write(f"""
                const windows = workspace.stackingOrder;
                const preview = windows.find(w => w.pid === {os.getppid()} && w.caption === "Quick View");
                if (preview) {{
                    preview.keepAbove = true;
                    if ({focus_pid} && preview.active) {{
                        const source = Array.from(windows).reverse().find(w => w.pid === {focus_pid} && w.normalWindow);
                        if (source) workspace.activeWindow = source;
                    }}
                }}
            """.encode())
            script.flush()
            source = f"/proc/{os.getpid()}/fd/{script.fileno()}"
            index, = call("/Scripting", "Scripting", "loadScript", GLib.Variant("(s)", (source,)))
            if index >= 0:
                path = f"/Scripting/Script{index}"
                try:
                    call(path, "Script", "run")
                finally:
                    call(path, "Script", "stop")
    except (OSError, GLib.Error):
        pass  # Selection following also works without KWin scripting.


_NUM_RE = re.compile(r"(\d+)")


def _natural_key(name):
    return tuple(int(part) if part.isdigit() else part.casefold() for part in _NUM_RE.split(name))


def _dolphin_sort_prefs(folder):
    """Read Dolphin's sort settings (defaults: folders first, hidden last, natural name)."""
    import configparser

    prefs = {"folders_first": True, "hidden_last": True, "role": "text", "descending": False}
    cfg_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    for candidate in (cfg_home / "dolphinrc", Path(folder) / ".directory"):
        if not candidate.is_file():
            continue
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read(candidate, encoding="utf-8")
        except (OSError, configparser.Error):
            continue
        if parser.has_section("General"):
            sec = parser["General"]
            if "SortFoldersFirst" in sec:
                prefs["folders_first"] = sec.get("SortFoldersFirst", "true").lower() == "true"
            if "SortHiddenLast" in sec:
                prefs["hidden_last"] = sec.get("SortHiddenLast", "true").lower() == "true"
        if parser.has_section("Dolphin"):
            sec = parser["Dolphin"]
            if "SortRole" in sec:
                prefs["role"] = sec.get("SortRole", "text").strip().lower()
            if "SortOrder" in sec:
                prefs["descending"] = sec.get("SortOrder", "0").strip() == "1"
            if "SortFoldersFirst" in sec:
                prefs["folders_first"] = sec.get("SortFoldersFirst", "true").lower() == "true"
            if "SortHiddenLast" in sec:
                prefs["hidden_last"] = sec.get("SortHiddenLast", "true").lower() == "true"
    return prefs


def dolphin_siblings(path, hidden):
    """Match Dolphin's visual sort order (folders first, hidden last, natural name/date/size)."""
    folder, current = os.path.split(path)
    try:
        with os.scandir(folder or ".") as scan:
            raw = [e for e in scan if hidden or e.name == current or not e.name.startswith(".")]
    except OSError:
        return [], None
    prefs = _dolphin_sort_prefs(folder or ".")

    def key(entry):
        is_dir = False
        mtime = 0.0
        size = 0
        try:
            is_dir = entry.is_dir()
            if prefs["role"] in ("modificationtime", "size"):
                st = entry.stat()
                mtime, size = st.st_mtime, st.st_size
        except OSError:
            pass
        hidden_rank = (1 if entry.name.startswith(".") else 0) if prefs["hidden_last"] else 0
        folder_rank = (0 if is_dir else 1) if prefs["folders_first"] else 0
        if prefs["role"] == "modificationtime":
            primary = (-mtime if prefs["descending"] else mtime, _natural_key(entry.name))
        elif prefs["role"] == "size":
            primary = (-size if prefs["descending"] else size, _natural_key(entry.name))
        else:
            primary = _natural_key(entry.name)
        return (hidden_rank, folder_rank, primary)

    entries = sorted(raw, key=key)
    if prefs["descending"] and prefs["role"] not in ("modificationtime", "size"):
        # Preserve hidden_last and folders_first grouping while reversing names within each group.
        grouped = {}
        for e in entries:
            k = key(e)[:2]
            grouped.setdefault(k, []).append(e)
        entries = [e for k in sorted(grouped) for e in reversed(grouped[k])]
    return entries, next((i for i, e in enumerate(entries) if e.name == current), None)


def siblings(path, hidden):
    folder, current = os.path.split(path)
    try:
        with os.scandir(folder or ".") as scan:
            entries = sorted((e for e in scan if hidden or e.name == current or not e.name.startswith(".")),
                             key=lambda e: e.name.casefold())
    except OSError:
        return [], None
    return entries, next((i for i, e in enumerate(entries) if e.name == current), None)


def requested_file(command, folder):
    name = json.loads(command)
    if name and name not in (".", "..") and "/" not in name and "\0" not in name:
        return os.path.join(folder, name)


def follow_local(origin, path, hidden):
    """Only acknowledge files Dolphin can reveal in the originating window."""
    from gi.repository import Gio, GLib

    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    folder = os.path.dirname(path)
    last = None
    while True:
        try:
            active, = bus.call_sync(*origin, INTERFACE, "isActiveWindow", None, None,
                                    Gio.DBusCallFlags.NO_AUTO_START, 350, None)
        except GLib.Error:
            return
        if (active, path) != last:
            print(json.dumps([active, os.path.basename(path), "local"]), flush=True)
            last = active, path
        if not select.select([sys.stdin], [], [], 0.1)[0]:
            continue
        command = sys.stdin.buffer.raw.readline().decode("ascii").strip()
        if not command:
            return
        if command.startswith('"'):
            target = requested_file(command, folder)
            if target and reveal(None, target, origin=origin):
                path = target
            continue
        entries, index = dolphin_siblings(path, hidden)
        if index is None:
            return
        step = -1 if command in ("left", "up") else 1
        index += step
        # Bound D-Bus probes when a large directory has a restrictive filter.
        deadline = time.monotonic() + 0.25
        while 0 <= index < len(entries) and time.monotonic() < deadline:
            target = entries[index].path
            if reveal(None, target, origin=origin):
                path = target
                break
            index += step


def _child_by_name(view, filename):
    try:
        count = view.get_child_count()
        for i in range(count):
            child = view.get_child_at_index(i)
            if child and child.get_name() == filename:
                return child
    except Exception:
        pass
    return None


def main(path, mode="preview", show_hidden="off", *origin):
    folder, filename = os.path.split(path)
    source, enabled = None, False
    try:
        if enabled := desktop_accessibility():
            from gi.repository import Atspi as A
            A.set_timeout(350, 700)
            # Prefer an exact match on filename so stale AT-SPI selection right after
            # Space/reopen never yanks QuickView to child 0; only fall back to moved
            # on the final attempt.
            attempts = 4 if origin else 1
            for attempt in range(attempts):
                if attempt:
                    time.sleep(0.06 if attempt < attempts - 1 else 0.15)
                allow_moved = bool(origin) and attempt == attempts - 1
                if source := find_view(A, folder, filename, origin, allow_moved=allow_moved):
                    break
        else:
            print(json.dumps([False, None, "no-access"]), flush=True)
    except ValueError:
        if not origin:
            return
    if not source:
        if origin:
            if enabled:  # Accessibility is on, yet this window never joined it.
                print(f"follow: wanted {origin} {path!r}; saw {describe(A)}", file=sys.stderr, flush=True)
                print(json.dumps([False, None, "unreadable"]), flush=True)
            try:
                if os.environ.get("WAYLAND_DISPLAY"):
                    keep_above()
                follow_local(origin, path, show_hidden == "on")
            except ImportError:
                return
        return
    frame, view = source
    window_ref = origin or window_target(frame)
    transfer_focus = mode == "dolphin" and bool(os.environ.get("WAYLAND_DISPLAY"))
    if os.environ.get("WAYLAND_DISPLAY") and not transfer_focus:
        keep_above()
    # Guard against stale AT-SPI selection on open/reopen (e.g. child 0):
    # never yank QuickView off `filename` until Dolphin's selection actually changes.
    init_item = selection(view)
    init_name = init_item.get_name() if init_item else None
    stale_startup = init_name if (init_name and init_name != filename) else None
    last = None
    while True:
        frame.clear_cache()
        view.clear_cache()
        if not view.get_state_set().contains(A.StateType.SHOWING) or not matches_folder(view, folder):
            return
        active = frame.get_state_set().contains(A.StateType.ACTIVE) or _dbus_active(window_ref)
        item = selection(view)
        name = item.get_name() if item else None
        if stale_startup is not None:
            if name == stale_startup or name is None:
                emitted = filename
            else:
                stale_startup = None
                emitted = name
        else:
            emitted = name
        if (active, emitted) != last:
            print(json.dumps([active, emitted]), flush=True)
            last = active, emitted
        if select.select([sys.stdin], [], [], 0.04)[0]:
            # Buffered readline can strand repeated arrows until another key arrives.
            command = sys.stdin.buffer.raw.readline().decode("ascii")
            if not command:
                return
            # Re-read the cursor for every queued key, even after a simultaneous click.
            current = (_child_by_name(view, filename) if stale_startup is not None else None) or selection(view)
            stale_startup = None
            if current and matches_folder(view, folder):
                if command.startswith('"'):
                    if path := requested_file(command, folder):
                        reveal(frame, path)
                else:
                    move(A, frame, view, current, command.strip(), folder)
        elif transfer_focus:
            # Let any arrows already queued in Quick View drain before changing receivers.
            keep_above(frame.get_process_id())
            transfer_focus = False


if __name__ == "__main__":
    main(*sys.argv[1:])
