"""Browse the bounded declaration outline without reading the source again."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qv.desktop import theme
from qv.documents.project_view import _sections
from qv.preview.action_ui import FramedButton


def page(window, shell, report, jump):
    panel = shell.theme
    body = QWidget()
    body.setStyleSheet("""
        QPushButton {{ background: {surface}; color: {text}; border: 1px solid {line};
                       border-radius: 6px; padding: 5px 9px; }}
        QPushButton:disabled {{ color: {text_muted}; }}
        QTreeWidget {{ background: {bg}; color: {text}; border: 1px solid {line}; border-radius: 6px; }}
        QTreeWidget::item {{ padding: 5px 6px; }}
        QTreeWidget::item:hover {{ background: {tree_hover}; }}
        QHeaderView::section {{ background: {surface}; color: {text_faint}; padding: 6px;
                                border: none; border-bottom: 1px solid {line}; }}
    """.format_map(panel))
    layout = QVBoxLayout(body)
    tools = QHBoxLayout()
    layout.addLayout(tools)
    search = QLineEdit(objectName="outlineSearch", placeholderText="Filter Structure")
    search.setAccessibleName(search.placeholderText())
    search.setClearButtonEnabled(True)
    tools.addWidget(search, 1)
    tree = QTreeWidget()
    tree.setAccessibleName(f"{report['kind']} Structure")
    tree.setHeaderLabels([report["kind"], "Line"])
    tree.setIndentation(16)
    tree.setTextElideMode(Qt.ElideMiddle)
    tree.header().setStretchLastSection(False)
    tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
    tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
    _sections(tree)
    layout.addWidget(tree, 1)
    actions = QHBoxLayout()
    layout.addLayout(actions)
    count = QLabel()
    actions.addWidget(count, 1)

    def button(row, title, icon, slot):
        control = FramedButton(title if row is actions else "")
        control.setAccessibleName(title)
        control.setToolTip(title)
        control.setIcon(theme.icon(icon, panel["text"]))
        control.clicked.connect(slot)
        row.addWidget(control)
        return control

    button(tools, "Expand All", "chevron-down", tree.expandAll)
    button(tools, "Collapse All", "chevron-right", tree.collapseAll)
    copy = button(actions, "Copy Name", "copy",
                  lambda: window._copy_text(tree.currentItem().text(0), "Name copied"))
    go = button(actions, "Go to Line", "code-xml", lambda: jump(int(tree.currentItem().text(1))))

    groups = {}
    section = None
    for badge, name, detail, level, line in report["outline"]:
        if badge == "§" and not detail:
            section = QTreeWidgetItem(tree, [name, str(line)])
            continue
        if level and section is not None:
            parent = section
        else:
            label = badge if badge in ("target", "stage") else detail or "Elements"
            if label not in groups:
                groups[label] = QTreeWidgetItem(tree, [label[0].upper() + label[1:]])
            parent = groups[label]
        item = QTreeWidgetItem(parent, [name, str(line)])
        item.setForeground(1, QColor(panel["text_faint"]))
        item.setToolTip(0, name.replace("<", "&lt;"))

    heads = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    icon = theme.icon("layers", theme.readable(theme.BLAZE, panel))
    for head in heads:
        head.setIcon(0, icon)
        head.setBackground(0, QColor(panel["surface_alt"]))
        head.setBackground(1, QColor(panel["surface_alt"]))
        font = head.font(0)
        font.setBold(True)
        head.setFont(0, font)
        head.setExpanded(True)

    def select(item):
        active = bool(item and item.text(1))
        go.setEnabled(active)
        copy.setEnabled(active and not item.text(0).endswith("…"))

    def collapsed(head):
        if tree.currentItem() and tree.currentItem().parent() is head:
            tree.setCurrentItem(None)

    def filter_rows(query):
        tree.setCurrentItem(None)
        query = query.strip().casefold()
        shown = 0
        for head in heads:
            match = query in head.text(0).casefold()
            found = match
            for i in range(head.childCount()):
                child = head.child(i)
                keep = match or query in child.text(0).casefold()
                child.setHidden(not keep)
                found |= keep
                shown += keep
            head.setHidden(not found)
            shown += bool(found and head.text(1))
            if query and found:
                head.setExpanded(True)
        count.setText(f"{shown:,} of {len(report['outline']):,}" if shown else "No Matches")

    tree.currentItemChanged.connect(select)
    tree.itemCollapsed.connect(collapsed)
    tree.itemActivated.connect(lambda item, _: jump(int(item.text(1))) if item.text(1) else None)
    search.textChanged.connect(filter_rows)
    select(None)
    filter_rows("")
    return body
