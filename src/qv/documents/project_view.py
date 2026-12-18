"""Local Git views. Git operations run in the repository sandbox."""

import json
import re
from pathlib import Path
from string import Template

from PySide6.QtCore import QProcess, QRegularExpression, Qt, QTimer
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
    QHeaderView,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QSplitter,
    QTabWidget,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
)
from shiboken6 import isValid

from qv.desktop import theme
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

    inline = QRegularExpression(r"<[^<>\n]+>|`[^`\n]+`|\[[^\[\]]+\]\([^()]+\)")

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
        elif self.kind == "README":
            if line.startswith(("#", "> ", "```")):
                self.setFormat(
                    0,
                    end,
                    self.styles["Untracked" if line.startswith("#") else "Added"],
                )
            elif match := re.match(r"\s*([-*+] |\d+\. )", line):
                self.setFormat(0, match.end(), self.styles["Modified"])
            matches = self.inline.globalMatch(line)
            while matches.hasNext():
                token = matches.next()
                colour = "Added" if token.captured().startswith("`") else "Renamed"
                self.setFormat(
                    token.capturedStart(), token.capturedLength(), self.styles[colour]
                )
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
    tabs = QTabWidget()
    tabs.setStyleSheet(
        Template("""
        QTabBar::tab { padding: 7px 11px; }
        QTabBar::tab:selected { color: $text; background: $surface;
            border-bottom: 2px solid $slider_handle; }
        QTreeWidget, QListWidget { background: $bg; color: $text; border: none; }
        QTreeWidget::item, QListWidget::item { padding: 6px 8px; }
        QTreeWidget::item:hover, QListWidget::item:hover { background: $tree_hover; }
        QTreeWidget::item:selected, QListWidget::item:selected { background: $sel_tree; color: $sel_text; }
        QHeaderView::section { background: $surface; color: $text_faint;
            padding: 6px; border: none; border-bottom: 1px solid $line; }
        QSplitter::handle { background: $line; }
    """).substitute(panel)
    )
    return tabs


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


def overview(window, shell, doc):
    root = window.current_path
    panel = shell.theme
    tabs = git_tabs(panel)
    tabs.setAccessibleName("Git Repository")
    tree = QTreeWidget()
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

    group(
        "Overview",
        "activity",
        "#87bafa",
        [
            *doc["stats"],
            ["Contributors", doc["contributors"]],
            ["Diff", " ".join(doc["totals"]) or "Clean"],
        ],
    )
    if doc.get("tracked_storage"):
        group(
            "Tracked Project Files",
            "files",
            "#d4a6ed",
            list(doc["tracked_storage"].items()),
        )
    languages = doc["languages"]
    if languages:
        total = sum(languages.values())
        group(
            "Languages",
            "code-xml",
            "#69c7b3",
            [(k, f"{v} files   ·   {v / total:.0%}") for k, v in languages.items()],
        )
    group(
        "References",
        "layers",
        "#e6ba71",
        [("Branches", ", ".join(doc["branches"])), ("Tags", ", ".join(doc["tags"]))],
    )
    tabs.addTab(tree, "Overview")
    split = QSplitter(Qt.Vertical if window.panel.width() < 900 else Qt.Horizontal)
    listing = QListWidget()
    listing.setAccessibleName("Changed Files")
    for code, path in doc["changes"]:
        label = status(code)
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
                split.addWidget(
                    plain("Untracked file. No Git history or diff.", "Changes", panel)
                )
            else:
                split.addWidget(revision(root, path, panel))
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
    if doc["readme"]:
        # Markdown parsing belongs in the sandboxed file preview.
        tabs.addTab(plain(doc["readme"], "README", panel), "README")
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
    if languages:
        shell.inspector.section("Languages", "by file")
        colours = ("#699ff0", "#5ec4b6", "#e6ba71", "#bc9aea", "#e07a9a", "#8fa1b3")
        shell.inspector.stack(
            [
                (name, count, f"{count:,}", colours[i % len(colours)])
                for i, (name, count) in enumerate(languages.items())
            ]
        )
    return tabs
