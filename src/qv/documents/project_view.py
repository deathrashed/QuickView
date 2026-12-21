"""Local Git views. Git operations run in the repository sandbox."""

import json
import re
from pathlib import Path
from string import Template

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QIcon,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QSplitter,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from qv.desktop import theme
from qv.desktop.settings_ui import SearchCombo
from qv.documents import extra_formats


def git_icon():
    return QIcon(str(theme.ARTWORK / "file-type-git.png"))


def status(code):
    if "U" in code or code in ("AA", "DD"):
        return "Conflict"
    return {
        "??": "Untracked",
        "A": "Added",
        "D": "Deleted",
        "R": "Renamed",
        "C": "Copied",
        "T": "Type Changed",
    }.get(code.strip(), "Modified")


COLOURS = {
    "Added": "#62cc94",
    "Deleted": "#ff8585",
    "Conflict": "#ff8585",
    "Modified": "#e6ba71",
    "Untracked": "#86b9f5",
    "Renamed": "#bb9bf7",
    "Copied": "#62cc94",
    "Type Changed": "#bb9bf7",
    "Clean": "#62cc94",
}


class GitText(QSyntaxHighlighter):
    """Decorate the original text without interpreting repository markup or links."""

    def __init__(self, edit, kind, panel):
        super().__init__(edit.document())
        self.kind = kind
        self.styles = {}
        for name, colour in COLOURS.items():
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(theme.readable(colour, panel)))
            fmt.setFontWeight(QFont.DemiBold)
            self.styles[name] = fmt

    def highlightBlock(self, text):
        if self.currentBlock().blockNumber() >= 4000:
            return
        line = text[:4096]
        end = self.currentBlock().length() - 1
        if self.kind == "Changes":
            if line.startswith(("diff --git", "--- ", "+++ ", "@@")):
                self.setFormat(0, end, self.styles["Untracked"])
            elif line.startswith(("+", "-")):
                self.setFormat(
                    0, end, self.styles["Added" if line[0] == "+" else "Deleted"]
                )
        elif self.kind in ("History", "Blame"):
            match = re.match(r"([| *\\/._-]*)(\^?[0-9a-f]{4,64})( \([^)]*\))?", line)
            if match:
                self.setFormat(0, match.start(2), self.styles["Renamed"])
                self.setFormat(match.start(2), len(match[2]), self.styles["Modified"])
                if match[3]:
                    self.setFormat(
                        match.start(3),
                        len(match[3].encode("utf-16-le")) // 2,
                        self.styles["Added" if self.kind == "History" else "Untracked"],
                    )
            elif self.kind == "History":
                self.setFormat(0, end, self.styles["Renamed"])
        elif self.kind == "Dependencies":
            if not self.currentBlock().previous().text():
                self.setFormat(0, end, self.styles["Untracked"])
            elif match := re.match(r"[\w./@-]+", line):
                self.setFormat(0, match.end(), self.styles["Added"])


def root_for(path):
    for root in Path(path).parents:
        if extra_formats._repository_root(root):
            return root
    return None


def plain(text, kind, panel):
    edit = QPlainTextEdit()
    edit.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
    edit.setReadOnly(True)
    edit.setLineWrapMode(QPlainTextEdit.NoWrap)
    edit.setAccessibleName(kind)
    edit.highlighter = GitText(edit, kind, panel)
    edit.setPlainText(text)
    return edit


def git_tabs(panel):
    from qv.preview.views import PreviewTabs

    tabs = PreviewTabs(panel, overflow_only=True)
    tabs.tabBar().setObjectName("gitTabs")
    tabs.setStyleSheet(page_style(panel))
    return tabs


def page_style(panel):
    return Template("""
        QTabBar#gitTabs::tab { background: transparent; padding: 8px 5px 6px;
            margin: 0 5px; border: none; border-bottom: 3px solid transparent; color: $text_faint; }
        QTabBar#gitTabs::tab:hover { color: $text; border-bottom-color: $line; }
        QTabBar#gitTabs::tab:selected { color: $text_bright; border-bottom-color: $ring; }
        QTabBar#gitTabs::tab:focus { background: $tree_hover; }
        QPushButton { background: $surface; color: $text; border: 1px solid $line;
            border-radius: 6px; padding: 5px 10px; }
        QPushButton:hover { background: $btn_hover; }
        QPushButton:focus { border-color: $slider_handle; }
        QPushButton:disabled { color: $text_muted; }
        QLineEdit, QFrame#choicePopup { background: $surface_alt; color: $text;
            border: 1px solid $input_border; border-radius: 6px; }
        QLineEdit { padding: 6px 9px; placeholder-text-color: $text_muted; }
        QLineEdit:focus { border-color: $ring; }
        QTreeWidget, QListView { background: $bg; color: $text; border: none; }
        QTreeWidget::item, QListView::item { padding: 6px 8px; }
        QTreeWidget::item:hover, QListView::item:hover { background: $tree_hover; }
        QTreeWidget::item:selected, QListView::item:selected { background: $sel_tree; color: $sel_text; }
        QHeaderView::section { background: $surface; color: $text_faint;
            padding: 6px; border: none; border-bottom: 1px solid $line; }
        QSplitter::handle { background: $line; }
    """).substitute(panel)


def revision(root, member, panel, code=None):
    tabs = git_tabs(panel)
    views = {
        label: plain("Loading…", label, panel)
        for label in ("Changes", "Blame", "History")
    }
    for label, edit in views.items():
        tabs.addTab(edit, label)
    process = QProcess(tabs)
    process.setStandardInputFile(QProcess.nullDevice())

    def display(*_):
        if not isValid(process) or not isValid(tabs):
            return
        try:
            reply = json.loads(bytes(process.readAllStandardOutput()))
        except ValueError:
            reply = {}
        for label, key in (
            ("Changes", "diff"),
            ("Blame", "blame"),
            ("History", "history"),
        ):
            edit = views[label]
            edit.setPlainText(
                reply.get(key)
                or ("No tracked changes." if key == "diff" else "Unavailable.")
            )
        if code is not None and isValid(code):
            code.set_changes(reply.get("marks"))
        edit = views["Changes"]
        highlights = []
        for line, text in enumerate(edit.toPlainText().splitlines()[:4000]):
            if text.startswith(("+", "-", "@@")):
                sel = QTextEdit.ExtraSelection()
                sel.cursor = QTextCursor(edit.document().findBlockByNumber(line))
                sel.format.setProperty(QTextFormat.FullWidthSelection, True)
                sel.format.setBackground(
                    QColor(
                        {"+": "#3446bb75", "-": "#34e76767", "@": "#344b95ea"}[text[0]]
                    )
                )
                highlights.append(sel)
        edit.setExtraSelections(highlights)

    process.finished.connect(display)
    process.errorOccurred.connect(display)
    try:
        command = extra_formats.repository_command(root, member)
    except ValueError:
        display()
    else:
        process.start(command[0], command[1:])
        QTimer.singleShot(6000, process, process.kill)
    return tabs


class _FilePane(QWidget):
    """Load the working-tree file only while its page is on screen."""

    def __init__(self, window, root, name=""):
        super().__init__()
        self.owner = window
        self.root = Path(root)
        self.name = name
        self.preview = None
        QVBoxLayout(self).setContentsMargins(0, 0, 0, 0)

    def target(self):
        relative = Path(self.name)
        if not relative.parts or relative.is_absolute() or "\0" in self.name:
            return None
        target = self.root
        for part in relative.parts:
            target /= part
            if part.startswith(".") or target.is_symlink():
                return None
        available = target.is_dir() if self.name.endswith("/") else target.is_file()
        return str(target) if available else None

    def select(self, name):
        self.name = name
        if self.isVisible():
            self.preview.stop()
            if path := self.target():
                self.preview.preview_path(path)
            else:
                self.preview.show_message("File no longer available.")

    def showEvent(self, event):
        from qv.preview.filmstrip import FilmPreview

        if self.preview is None:
            self.preview = FilmPreview(self.owner)
            self.layout().addWidget(self.preview)
        self.owner._shell.file_preview = self.preview
        self.select(self.name)

    def hideEvent(self, event):
        if self.preview:
            self.preview.stop()
            if getattr(self.owner._shell, "file_preview", None) is self.preview:
                self.owner._shell.file_preview = None


def _reader(window, root, label, entries):
    page = QWidget()
    layout = QVBoxLayout(page)
    files = SearchCombo()
    files.setAccessibleName(label + " Files")
    files.setSizeAdjustPolicy(SearchCombo.AdjustToMinimumContentsLengthWithIcon)
    for name in entries:
        files.addItem(window._file_icon(name), name)
    pane = _FilePane(window, root, files.currentText())
    files.currentTextChanged.connect(pane.select)
    layout.addWidget(files)
    layout.addWidget(pane, 1)
    return page


def _sections(tree):
    tree.setExpandsOnDoubleClick(False)
    tree.itemClicked.connect(
        lambda item, _: (
            item.setExpanded(not item.isExpanded()) if item.childCount() else None
        )
    )


def _resources(window, root, groups, panel):
    from qv.preview import action_ui

    page = QWidget()
    layout = QVBoxLayout(page)
    search = QLineEdit(placeholderText="Filter Resources")
    search.setAccessibleName("Filter Resources")
    search.setClearButtonEnabled(True)
    layout.addWidget(search)
    actions = QHBoxLayout()
    layout.addLayout(actions)
    tree = QTreeWidget()
    tree.setAccessibleName("Repository resources")
    tree.setHeaderHidden(True)
    tree.setTextElideMode(Qt.ElideMiddle)
    _sections(tree)
    split = QSplitter(Qt.Vertical)
    split.addWidget(tree)
    pane = _FilePane(window, root)
    split.addWidget(pane)
    split.setChildrenCollapsible(False)
    split.setSizes([130, 360])
    pane.hide()
    layout.addWidget(split)
    for title, icon_name, slot in (
        ("Expand All", "chevron-down", tree.expandAll),
        ("Collapse All", "chevron-right", tree.collapseAll),
    ):
        button = action_ui.FramedButton(title, radius=5)
        button.setIcon(theme.icon(icon_name, panel["text"]))
        button.clicked.connect(slot)
        actions.addWidget(button)
    actions.addStretch()
    preview = action_ui.FramedButton("Open File", radius=5)
    preview.setIcon(theme.icon("folder-open", panel["text"]))
    preview.setEnabled(False)
    actions.addWidget(preview)
    for category, paths in groups.items():
        head = QTreeWidgetItem(tree, [category])
        head.setBackground(0, QColor(panel["surface_alt"]))
        head.setIcon(
            0,
            theme.icon(
                "layers" if category == "Components" else "files", panel["text"]
            ),
        )
        for path in paths:
            item = QTreeWidgetItem(head, [path])
            item.setIcon(0, window._file_icon(path, path.endswith("/")))
            item.setToolTip(0, path.replace("<", "&lt;"))
        head.setExpanded(len(groups) == 1)

    def filter_resources(query):
        tree.setCurrentItem(None)
        for i in range(tree.topLevelItemCount()):
            group = tree.topLevelItem(i)
            matches = 0
            for j in range(group.childCount()):
                child = group.child(j)
                match = query.casefold() in child.text(0).casefold()
                child.setHidden(not match)
                matches += match
            group.setHidden(not matches)
            if query and matches:
                group.setExpanded(True)

    search.textChanged.connect(filter_resources)

    def select(item):
        name = item.text(0) if item and item.parent() else ""
        preview.setEnabled(bool(name))
        preview.setText("Open Folder" if name.endswith("/") else "Open File")
        if name:
            pane.select(name)
        pane.setVisible(bool(name))
        if name:
            QTimer.singleShot(0, tree, lambda: tree.scrollToItem(tree.currentItem()))

    def open_file():
        if not preview.isEnabled():
            return
        if path := pane.target():
            window._open_folder_child(path)
        else:
            window.notify("File no longer available.", "error")

    tree.currentItemChanged.connect(select)
    tree.itemActivated.connect(lambda *_: open_file())
    preview.clicked.connect(open_file)
    return page


def overview(window, shell, doc):
    root = window.current_path
    panel = shell.theme
    tabs = git_tabs(panel)
    tabs.setAccessibleName("Git Repository")
    tree = QTreeWidget()
    _sections(tree)
    tree.setHeaderLabels(["Project", "Details"])
    tree.setColumnWidth(0, 185)
    tree.setIndentation(16)
    tree.setTextElideMode(Qt.ElideMiddle)

    def group(name, icon, colour, items):
        head = QTreeWidgetItem(tree, [name])
        ink = theme.readable(colour, panel)
        head.setIcon(0, theme.icon(icon, ink))
        head.setForeground(0, QColor(ink))
        head.setFirstColumnSpanned(True)
        head.setBackground(0, QColor(panel["surface_alt"]))
        font = head.font(0)
        font.setBold(True)
        head.setFont(0, font)
        for key, value in items:
            item = QTreeWidgetItem(head, [str(key), str(value)])
            item.setForeground(0, QColor(panel["text_faint"]))
            if key in ("Branch", "Changes", "Diff"):
                colour = COLOURS[
                    "Modified" if key != "Branch" and doc["changes"] else "Clean"
                ]
                item.setForeground(1, QColor(theme.readable(colour, panel)))
            item.setToolTip(1, str(value).replace("<", "&lt;"))
        head.setExpanded(True)

    staged = len(doc.get("staged", ()))
    group(
        "Overview",
        "activity",
        theme.AMBER,
        [
            *doc["stats"],
            ["Staged", "500+" if staged > 500 else staged],
            ["Contributors", doc["contributors"]],
            ["Diff", " ".join(doc["totals"]) or "Clean"],
        ],
    )
    if doc.get("tracked_storage"):
        group(
            "Tracked Project Files",
            "files",
            theme.ORANGE,
            list(doc["tracked_storage"].items()),
        )
    languages = doc["languages"]
    if languages:
        total = sum(languages.values())
        group(
            "Languages",
            "code-xml",
            theme.TURBO,
            [(k, f"{v} files   ·   {v / total:.0%}") for k, v in languages.items()],
        )
    group(
        "References",
        "layers",
        theme.BLAZE,
        [("Branches", ", ".join(doc["branches"])), ("Tags", ", ".join(doc["tags"]))],
    )
    tabs.addTab(tree, "Overview")
    split = QSplitter(Qt.Vertical if window.panel.width() < 900 else Qt.Horizontal)
    listing = QListWidget()
    listing.setAccessibleName("Changed Files")
    by_status = {}
    for code, path in doc["changes"]:
        label = status(code)
        by_status.setdefault(label, []).append(listing.count())
        item = QListWidgetItem(window._file_icon(path), f"{label}   {path}", listing)
        item.setForeground(QColor(theme.readable(COLOURS[label], panel)))
        item.setToolTip(f"{code}  {path}".replace("<", "&lt;"))
    if not doc["changes"]:
        listing.addItem("Clean")
    listing.setTextElideMode(Qt.ElideMiddle)
    split.addWidget(listing)
    hint = "Select a changed file." if doc["changes"] else "Working tree clean."
    split.addWidget(plain(hint, "Changes", panel))
    split.setSizes([250, 480])
    split.setStretchFactor(1, 1)

    def choose(index):
        if 0 <= index < len(doc["changes"]):
            old = split.widget(1)
            old.setParent(None)
            old.deleteLater()
            code, path = doc["changes"][index]
            if code == "??":
                split.addWidget(_FilePane(window, root, path))
            else:
                details = revision(root, path, panel)
                if "D" not in code:
                    details.addTab(_FilePane(window, root, path), "File")
                split.addWidget(details)
            split.setStretchFactor(1, 1)

    listing.currentRowChanged.connect(choose)
    tabs.addTab(split, "Changes")
    tabs.addTab(
        plain("\n".join(doc["graph"]) or "No commits yet.", "History", panel), "History"
    )
    if doc.get("worktrees"):
        worktrees = QTreeWidget()
        worktrees.setRootIsDecorated(False)
        worktrees.setHeaderLabels(["Path", "Branch", "Working Tree"])
        worktrees.setTextElideMode(Qt.ElideMiddle)
        worktrees.header().setStretchLastSection(False)
        worktrees.header().setSectionResizeMode(0, QHeaderView.Stretch)
        worktrees.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        for path, branch in doc["worktrees"]:
            state = "Not Inspected"
            if path == "/work":
                path = str(root)
                state = "Modified" if doc["changes"] else "Clean"
            item = QTreeWidgetItem(worktrees, [path, branch, state])
            item.setToolTip(0, path.replace("<", "&lt;"))
            item.setIcon(0, window._file_icon(path, True))
            item.setForeground(1, QColor(theme.readable("#87bafa", panel)))
            item.setForeground(
                2,
                QColor(theme.readable(COLOURS.get(state, panel["text_faint"]), panel)),
            )
        tabs.addTab(worktrees, "Worktrees")
    if doc.get("readme_path"):
        tabs.addTab(_FilePane(window, root, doc["readme_path"]), "README")
    if guides := doc.get("documentation"):
        tabs.addTab(_reader(window, root, "Documentation", guides), "Documentation")
    if doc.get("install") or doc.get("installers"):
        from qv.preview.launch import install_project

        if doc.get("install"):
            page = _reader(window, root, "Install", doc["install"])
        else:
            page = QWidget()
            QVBoxLayout(page).addStretch()
        install_project(window, shell, page, root, doc.get("installers", {}))
        if doc.get("install") or page.layout().count() > 1:
            tabs.addTab(page, "Install")
    if groups := doc.get("resources"):
        tabs.addTab(_resources(window, root, groups, panel), "Resources")
    if doc["dependencies"]:
        tabs.addTab(
            plain(
                "\n\n".join(
                    f"{name}\n{lines}" for name, lines in doc["dependencies"].items()
                ),
                "Dependencies",
                panel,
            ),
            "Dependencies",
        )
    if by_status:
        def jump(label):
            rows = by_status[label]
            current = listing.currentRow()
            target = next((row for row in rows if row > current), rows[0])
            tabs.setCurrentWidget(split)
            listing.setCurrentRow(target)
            listing.scrollToItem(listing.item(target))
            listing.setFocus()

        shell.inspector.section("Working Tree", hint="Select a status to visit the next changed file")
        shell.inspector.stack(
            [(label, len(rows), str(len(rows)), theme.readable(COLOURS[label], panel))
             for label, rows in by_status.items()],
            on_select=jump,
        )
    if languages:
        shell.inspector.section("Languages", "by file")
        from qv.preview.views import CHART_COLOURS

        shell.inspector.stack(
            [
                (name, count, f"{count:,}", CHART_COLOURS[i % len(CHART_COLOURS)])
                for i, (name, count) in enumerate(languages.items())
            ]
        )
    return tabs
