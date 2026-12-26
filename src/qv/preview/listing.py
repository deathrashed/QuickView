"""Copy a folder as a text tree, or export its listing as a table."""

import csv
import io
import os
import re
import time
from collections import deque
from fnmatch import translate
from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QMenu, QSpinBox

from qv.documents.extra_readers import PROJECT_DIRS
from qv.preview import file_tools
from qv.preview.record_pages import _csv_cell
from qv.preview.views import human_size, natural

# shortcut: fixed limits; make them settings if anyone asks for deeper trees.
MAX_DEPTH = 4
MAX_ENTRIES = 2000
HEADERS = ("Name", "Type", "Bytes", "Modified")


def _ignore_rules(folder):
    """One folder's .gitignore as (folder, regex, negated, folders only)."""
    try:
        with open(os.path.join(folder, ".gitignore"), encoding="utf-8", errors="replace") as handle:
            lines = handle.read(65536).splitlines()[:500]
    except OSError:
        return []
    rules = []
    for line in lines:
        line = line.rstrip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        line = line.removeprefix("!")
        folders_only = line.endswith("/")
        line = line.strip("/") if not line.startswith("/") else line.rstrip("/")
        anchored = "/" in line
        pattern = ""
        for part in re.split(r"(\*\*/|/\*\*|\*|\?|\[[^]]*\])", line.removeprefix("/")):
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


def tree(root, list_folder, *, depth=MAX_DEPTH, hidden=None, sizes=False, fence=False, ignore=False):
    """`list_folder` is the folder view's lister, so hidden files and sorting match it."""
    lines = [os.path.basename(os.path.normpath(root)) or root]

    def listed(folder, rules):
        entries, _ = list_folder(folder, hidden_files=hidden)
        if not ignore:
            return entries, rules
        # shortcut: only .gitignore files from this folder down; ask git itself if that matters.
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

    if not walk(root, listed(root, []), "", 1):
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


# shortcut: searched on the UI thread, so bounded; move to a worker if big trees feel slow.
SEARCH_SECONDS = 0.3
SEARCH_RESULTS = 500


def search(root, query, hidden, hide=lambda name: False, match=lambda name, is_dir: True):
    """Entries below `root` whose name holds `query`, nearest first, named by relative path."""
    found, queue = [], deque([""])
    deadline = time.monotonic() + SEARCH_SECONDS
    query = query.casefold()
    while queue and len(found) < SEARCH_RESULTS and time.monotonic() < deadline:
        relative = queue.popleft()
        try:
            with os.scandir(os.path.join(root, relative)) as entries:
                children = sorted(entries, key=lambda e: natural(e.name))
        except OSError:
            continue
        for entry in children:
            if not hidden and entry.name.startswith(".") or hide(entry.name):
                continue
            name = os.path.join(relative, entry.name)
            try:
                st = entry.stat(follow_symlinks=False)
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if query in entry.name.casefold() and match(entry.name, is_dir):
                found.append((name, is_dir, None if is_dir else st.st_size, st.st_mtime))
            if is_dir and entry.name not in PROJECT_DIRS:
                queue.append(name)
    return found[:SEARCH_RESULTS]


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
