"""Copy a folder as a text tree, or export its listing as a table."""

import csv
import heapq
import io
import os
import re
import time
from collections import deque
from fnmatch import translate
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QMenu, QSpinBox

from qv.documents.extra_readers import PROJECT_DIRS
from qv.preview import file_tools
from qv.preview.record_pages import _csv_cell
from qv.preview.views import human_size, natural

# shortcut: fixed limits; make them settings if anyone asks for deeper trees.
MAX_DEPTH = 4
MAX_ENTRIES = 2000
HEADERS = ("Name", "Type", "Bytes", "Modified")


def _ignore_rules(folder, filename=".gitignore"):
    """One folder's .gitignore as (folder, regex, negated, folders only)."""
    try:
        source = Path(folder) / filename
        if source.is_symlink() or not source.is_file():
            return []
        with source.open(encoding="utf-8", errors="replace") as handle:
            lines = handle.read(65536).splitlines()[:500]
    except OSError:
        return []
    rules = []
    for line in lines:
        line = line.rstrip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        line = line.removeprefix("!").replace(r"\ ", " ").replace(r"\!", "!").replace(r"\#", "#")
        folders_only = line.endswith("/")
        line = line.strip("/") if not line.startswith("/") else line.rstrip("/")
        anchored = "/" in line
        pattern = ""
        for part in re.split(r"(\*\*/|/\*\*$|\*|\?|\[[^]]*\])", line.removeprefix("/")):
            pattern += {"**/": "(?:.*/)?", "/**": "/.*", "*": "[^/]*", "?": "[^/]"}.get(
                part) or (part.replace("[!", "[^") if part.startswith("[") and part.endswith("]")
                          else re.escape(part))
        try:
            rules.append((folder, re.compile(("" if anchored else "(?:.*/)?") + pattern + "\\Z"),
                          negated, folders_only))
        except re.error:
            continue
    return rules


def _ignored(rules, path, is_dir):
    ignored = False
    for folder, pattern, negated, folders_only in rules:
        if (is_dir or not folders_only) and pattern.match(os.path.relpath(path, folder)):
            ignored = not negated
    return ignored


def _parent_rules(root):
    folder = Path(root).absolute()
    parents = []
    for base in (folder, *folder.parents):
        git = base / ".git"
        if git.exists():
            rules = _ignore_rules(base, ".git/info/exclude") if git.is_dir() and not git.is_symlink() else []
            for child in reversed(parents):
                rules.extend(_ignore_rules(child.parent))
                if _ignored(rules, child, True):
                    return None  # Git does not descend into excluded directories.
            return rules
        parents.append(base)
    return []


def tree(root, list_folder, *, depth=MAX_DEPTH, hidden=None, sizes=False, fence=False, ignore=False):
    """`list_folder` is the folder view's lister, so hidden files and sorting match it."""
    lines = [os.path.basename(os.path.normpath(root)) or root]

    def listed(folder, rules):
        entries, _ = list_folder(folder, hidden_files=hidden)
        if not ignore:
            return entries, rules
        rules = rules + _ignore_rules(folder)
        return [e for e in entries if e[0] != ".git"
                and not _ignored(rules, os.path.join(folder, e[0]), e[1])], rules

    def walk(folder, found, indent, level):
        entries, rules = found
        for index, (name, is_dir, size, *_) in enumerate(entries):
            if len(lines) > MAX_ENTRIES:
                return False
            last = index == len(entries) - 1
            full = os.path.join(folder, name)
            children = None
            if os.path.islink(full):
                name += f" -> {os.readlink(full)}"
            elif is_dir:
                try:
                    if name not in PROJECT_DIRS and level < depth:
                        children = listed(full, rules)
                    else:
                        with os.scandir(full) as inside:
                            name += " …" if any(inside) else ""
                except OSError:
                    name += " (unreadable)"
            elif sizes and size is not None:
                name += f"  ({human_size(size)})"
            lines.append(indent + ("└── " if last else "├── ") + name)
            if children and not walk(full, children, indent + ("    " if last else "│   "), level + 1):
                return False
        return True

    inherited = _parent_rules(root) if ignore else []
    if inherited is not None and not walk(root, listed(root, inherited), "", 1):
        lines.append(f"… stopped after {MAX_ENTRIES:,} entries")
    # A newline in a file name must not forge extra rows.
    text = "\n".join(line.replace("\n", "\\n").replace("\r", "\\r") for line in lines)
    return f"```\n{text}\n```" if fence else text


class TreeOptions(QDialog):
    """Choose what the tree holds, then copy it or save it."""

    def __init__(self, window, root):
        super().__init__(window)
        self.window_, self.root = window, root
        self.setWindowTitle("Copy Tree")
        form = QFormLayout(self)
        self.depth = QSpinBox()
        self.depth.setRange(1, 12)
        self.depth.setValue(MAX_DEPTH)
        form.addRow("Depth", self.depth)
        self.hidden = QCheckBox("Include hidden files")
        self.hidden.setChecked(window.show_hidden_files())
        self.sizes = QCheckBox("Show file sizes")
        self.ignore = QCheckBox("Skip what .gitignore lists")
        self.fence = QCheckBox("Wrap in a Markdown code fence")
        for box in (self.hidden, self.sizes, self.ignore, self.fence):
            form.addRow(box)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.copy = buttons.addButton("Copy", QDialogButtonBox.AcceptRole)
        self.save = buttons.addButton("Save…", QDialogButtonBox.ActionRole)
        self.copy.clicked.connect(self._copy)
        self.save.clicked.connect(self._save)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def text(self, **extra):
        options = dict(depth=self.depth.value(), hidden=self.hidden.isChecked(),
                       sizes=self.sizes.isChecked(), ignore=self.ignore.isChecked(),
                       fence=self.fence.isChecked())
        return tree(self.root, self.window_._list_folder, **{**options, **extra})

    def _copy(self):
        self.window_._copy_text(self.text(), "Tree copied")
        self.accept()

    def _save(self):
        name = Path(self.root).name or "folder"
        target, _chosen = QFileDialog.getSaveFileName(
            self.window_, "Save Tree", str(Path(self.root).parent / f"{name}-tree.txt"),
            "Text (*.txt);;Markdown (*.md)", options=QFileDialog.DontConfirmOverwrite,
        )
        if not target:
            return
        extra = {"fence": True} if target.lower().endswith(".md") else {}
        _publish(self.window_, target, (self.text(**extra) + "\n").encode(), "Tree saved")
        self.accept()


def _publish(window, target, data, done):
    try:
        file_tools.publish_copy(target, data)
    except FileExistsError as exc:
        window.notify(str(exc), "followup")
    except OSError as exc:
        window.notify(f"Export failed — {exc.strerror or exc}", "failure")
    else:
        window.notify(done)


SEARCH_SECONDS = 0.3
SEARCH_RESULTS = 500


def search(root, query, hidden, hide=lambda name: False, match=lambda name, is_dir: True):
    """Entries below `root` whose name holds `query`, nearest first, named by relative path."""
    return [row for row in _search_steps(root, query, hidden, hide, match) if row]


def _search_steps(root, query, hidden, hide, match):
    """Yield between directory reads and stats, even in one very large folder."""
    queue = deque([""])
    deadline = time.monotonic() + SEARCH_SECONDS
    query = query.casefold()
    found = 0
    while queue and time.monotonic() < deadline:
        relative = queue.popleft()
        children = []
        yield None
        try:
            with os.scandir(os.path.join(root, relative)) as entries:
                for entry in entries:
                    if time.monotonic() >= deadline:
                        return
                    if (hidden or not entry.name.startswith(".")) and not hide(entry.name):
                        heapq.heappush(children, (natural(entry.name), entry.name, entry))
                    yield None
        except OSError:
            continue
        while children and time.monotonic() < deadline:
            _, _, entry = heapq.heappop(children)
            name = os.path.join(relative, entry.name)
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
                if is_dir and entry.name not in PROJECT_DIRS:
                    queue.append(name)
                if query in entry.name.casefold() and match(entry.name, is_dir):
                    st = entry.stat(follow_symlinks=False)
                    yield name, is_dir, None if is_dir else st.st_size, st.st_mtime
                    found += 1
                    if found >= SEARCH_RESULTS:
                        return
                    continue
            except OSError:
                pass
            yield None


class FolderSearch(QTimer):
    """Keep one bounded search per preview and discard superseded results."""

    finished = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.timeout.connect(self._resume)
        parent.destroyed.connect(self.cancel)
        self.key = self.steps = None
        self.results = []

    def cancel(self):
        self.stop()
        if self.steps is not None:
            self.steps.close()
        self.key = self.steps = None
        self.results = []

    def run(self, root, query, hidden, hide, suffixes):
        suffixes = frozenset(suffixes)
        key = (root, query, hidden, hide, suffixes)
        if key != self.key:
            def of_type(name, is_dir):
                suffix = os.path.splitext(name)[1].casefold() or "No Extension"
                return not suffixes or not is_dir and suffix in suffixes

            self.cancel()
            self.key = key
            self.steps = _search_steps(root, query, hidden, matcher(hide), of_type)
            if not self._batch():
                self.start(0)
        return [] if self.isActive() else self.results

    def _batch(self):
        until = time.monotonic() + 0.004
        for _ in range(128):
            try:
                row = next(self.steps)
            except StopIteration:
                self.steps = None
                return True
            if row:
                self.results.append(row)
            if time.monotonic() >= until:
                break
        return False

    def _resume(self):
        if self._batch():
            self.stop()
            self.finished.emit()


def matcher(rules):
    """A test for names against comma separated wildcards, or regular expressions after re:."""
    patterns = []
    for rule in filter(None, (part.strip() for part in rules.split(","))):
        try:
            patterns.append(re.compile(rule[3:] if rule.startswith("re:") else translate(rule)))
        except re.error:
            continue
    return lambda name: any(pattern.fullmatch(name) for pattern in patterns)


def select_menu(window):
    """Rules that pick rows in the folder view: by age, size or type."""
    month_ago = time.time() - 30 * 86400
    kinds = window._shell.file_types
    rules = [("Older Than 30 Days", lambda e: e[3] and e[3] < month_ago),
             ("Larger Than 10 MB", lambda e: (e[2] or 0) > 10_000_000)]
    rules += [(f"All {kind}", lambda e, kind=kind: kinds.get(e[0]) == kind)
              for kind in sorted({kinds[e[0]] for e in window._filtered_folder_entries()})]
    menu = QMenu(window)
    menu.setAccessibleName("Select by Rule")
    for label, rule in rules:
        menu.addAction(label).triggered.connect(lambda _=False, rule=rule: window._select_rows(rule))
    return menu


def rows(entries):
    for name, is_dir, size, modified in entries:
        yield (name, "Folder" if is_dir else "File", "" if size is None else str(size),
               time.strftime("%Y-%m-%d %H:%M", time.localtime(modified)) if modified else "")


def as_csv(entries):
    out = io.StringIO(newline="")
    writer = csv.writer(out, quoting=csv.QUOTE_ALL)
    writer.writerow(HEADERS)
    writer.writerows(map(_csv_cell, row) for row in rows(entries))
    return out.getvalue().encode("utf-8-sig")


def as_markdown(entries):
    def line(cells):
        return "| " + " | ".join(
            c.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ").replace("\r", " ")
            for c in cells) + " |\n"

    return (line(HEADERS) + line(("---",) * len(HEADERS))
            + "".join(map(line, rows(entries)))).encode()


def export(window, folder):
    entries = window._filtered_folder_entries()
    if window._shell.search.isActive():
        window.notify("Search is still running. Export when the results appear.", "followup")
        return
    name = Path(folder).name or "folder"
    target, chosen = QFileDialog.getSaveFileName(
        window, "Export Listing", str(Path(folder).parent / f"{name}-listing.csv"),
        "CSV (*.csv);;Markdown (*.md)", options=QFileDialog.DontConfirmOverwrite,
    )
    if not target:
        return
    markdown = target.lower().endswith(".md")
    if not markdown and chosen.startswith("Markdown"):
        target, markdown = str(Path(target).with_suffix(".md")), True
    _publish(window, target, (as_markdown if markdown else as_csv)(entries), "Listing exported")
