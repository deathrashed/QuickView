"""Browse the visible records in a sortable, searchable document table."""

import csv
import io
import re
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qv.desktop import theme
from qv.preview import file_tools
from qv.preview.views import SectionTabs

KINDS = {
    "DBF": ("Data", "Record", None, None, "Copy Field", None),
    "RSS": ("Entries", "Entry", "Authors", 2, "Copy Title", 0),
    "Atom": ("Entries", "Entry", "Authors", 2, "Copy Title", 0),
    "OPML": ("Outlines", "Subscription", "Levels", 1, "Copy Website", 3),
    "Evernote": ("Notes", "Note", "Tags", 3, "Copy Tags", 3),
    "OFX": ("Transactions", "Transaction", "Types", 1, "Copy Amount", 3),
    "QFX": ("Transactions", "Transaction", "Types", 1, "Copy Amount", 3),
    "XLIFF": ("Units", "Translation", "Status", 3, "Copy Source", 1),
}


def _csv_cell(value):
    # Keep plain negative amounts numeric, neutralize spreadsheet formulas.
    if value.lstrip().startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    ) and not re.fullmatch(r"-[0-9]+(?:\.[0-9]+)?", value):
        return "'" + value
    return value


def attach(window, shell, doc, table, tabs=None):
    kind = doc["kind"]
    if kind not in KINDS or not table.rowCount():
        return table
    listing, detail, breakdown, group_col, action, copy_col = KINDS[kind]
    if tabs is None:
        tabs = SectionTabs(shell.theme, overflow_only=True)
        tabs.addTab(table, listing)
    page = QWidget()
    layout = QVBoxLayout(page)
    nav = QHBoxLayout()
    previous, position, following = (
        QPushButton("Previous"),
        QLabel(),
        QPushButton("Next"),
    )
    nav.addWidget(previous)
    nav.addStretch()
    nav.addWidget(position)
    nav.addStretch()
    nav.addWidget(following)
    previous.setIcon(theme.icon("chevron-left", shell.theme["text_soft"]))
    following.setIcon(theme.icon("chevron-right", shell.theme["text_soft"]))
    layout.addLayout(nav)
    reader = QTextEdit(readOnly=True)
    reader.setAccessibleName(detail)
    panel = shell.theme
    reader.setStyleSheet(
        f"QTextEdit {{background: {panel['bg']}; color: {panel['text']};"
        f"border: 1px solid {panel['line']}; border-radius: 6px;}}"
    )
    reader.document().setDocumentMargin(18)
    layout.addWidget(reader)
    tabs.addTab(page, detail)

    def cells(row):
        return [table.item(row, i).text() for i in range(table.columnCount())]

    def visible():
        return [i for i in range(table.rowCount()) if not table.isRowHidden(i)]

    def export():
        out = io.StringIO(newline="")
        writer = csv.writer(out, quoting=csv.QUOTE_ALL)
        writer.writerow(map(_csv_cell, doc["headers"]))
        for row in visible():
            writer.writerow(map(_csv_cell, cells(row)))
        path = window.current_path
        file_tools.save_copy(
            window,
            path,
            f"{Path(path).stem}-preview.csv",
            out.getvalue().encode("utf-8-sig"),
        )

    def copy():
        column = table.currentColumn() if copy_col is None else copy_col
        window._copy_text(table.item(table.currentRow(), column).text(), "Copied")

    buttons = shell.inspector.file_actions([(action, copy), ("Export CSV", export)])
    buttons["Export CSV"].setToolTip("Save visible preview rows in table order")

    def refresh(*_):
        shown = visible()
        row = table.currentRow()
        index = shown.index(row) if row in shown else -1
        values = cells(row) if index >= 0 else []
        previous.setEnabled(index > 0)
        following.setEnabled(0 <= index < len(shown) - 1)
        position.setText(
            f"{detail} {index + 1:,} of {len(shown):,}" if values else "No Matches"
        )
        buttons["Export CSV"].setEnabled(bool(shown))
        column = table.currentColumn() if copy_col is None else copy_col
        value = values[column] if values else ""
        buttons[action].setEnabled(bool(value) and not value.endswith("…"))
        if not values:
            reader.setPlainText("No matching records.")
            return
        title = values[2] if kind in ("OFX", "QFX") else values[0]
        fields = "".join(
            f'<tr bgcolor="{panel["surface_alt"]}">'
            f'<td width="25%" style="color:{panel["text_faint"]}">{escape(label)}</td>'
            f'<td style="white-space:pre-wrap">{escape(value or "—")}</td></tr>'
            for label, value in zip(doc["headers"], values)
        )
        reader.setHtml(
            f'<b style="color:{panel["ring"]}">{escape(kind)} &nbsp; / &nbsp; {detail.upper()}</b>'
            f"<h2>{escape(title or detail)}</h2>"
            f'<table width="100%" cellspacing="3" cellpadding="8">{fields}</table>'
        )

    def navigate(delta):
        shown = visible()
        index = shown.index(table.currentRow())
        table.setCurrentCell(shown[index + delta], table.currentColumn())

    previous.clicked.connect(lambda: navigate(-1))
    following.clicked.connect(lambda: navigate(1))
    table.cellDoubleClicked.connect(lambda *_: tabs.setCurrentWidget(page))
    table.currentCellChanged.connect(refresh)
    search = shell.findChild(QLineEdit, "facetSearch")
    if not breakdown:
        search.textChanged.connect(refresh)
        table.model().layoutChanged.connect(refresh)
        refresh()
        return tabs

    tree = QTreeWidget()
    tree.setAccessibleName(breakdown)
    tree.setHeaderLabels([breakdown, listing])
    tree.header().setStretchLastSection(False)
    tree.header().setSectionResizeMode(0, tree.header().ResizeMode.Stretch)
    tree.setExpandsOnDoubleClick(False)
    tabs.addTab(tree, breakdown)

    def rebuild(*_):
        refresh()
        if tabs.currentWidget() != tree:
            return
        tree.clear()
        groups = {}
        for row in visible():
            values = cells(row)
            group = values[group_col]
            keys = group.split(", ")[:16] if kind == "Evernote" else [group]
            title = values[{"OFX": 2, "QFX": 2, "XLIFF": 1}.get(kind, 0)] or values[0]
            for key in keys:
                if key not in groups:
                    groups[key] = QTreeWidgetItem(tree, [key or "Unspecified"])
                secondary = values[3] if kind in ("OFX", "QFX") else ""
                item = QTreeWidgetItem(groups[key], [title or "—", secondary])
                item.setData(0, Qt.UserRole, row)
        for group in groups.values():
            group.setIcon(
                0, theme.icon("layers", theme.readable(theme.ORANGE, shell.theme))
            )
            for col in (0, 1):
                group.setBackground(col, QColor(shell.theme["surface_alt"]))
            font = group.font(0)
            font.setBold(True)
            group.setFont(0, font)
            group.setText(1, f"{group.childCount():,}")
            group.setExpanded(len(groups) == 1 or table.rowCount() <= 20)

    def drill(item, column):
        if item.parent() is None:
            item.setExpanded(not item.isExpanded())
        else:
            table.setCurrentCell(item.data(0, Qt.UserRole), 0)
            tabs.setCurrentWidget(page)

    table.model().layoutChanged.connect(rebuild)
    tabs.currentChanged.connect(rebuild)
    tree.itemActivated.connect(drill)
    search.textChanged.connect(rebuild)
    if choice := shell.findChild(QComboBox, "facetGroup"):
        choice.currentIndexChanged.connect(rebuild)
    refresh()
    return tabs
