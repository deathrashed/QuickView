# QuickView — a Quick Look style file previewer for KDE Plasma.
# Copyright (C) 2026 Mustapha Alioglou
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the
# Free Software Foundation, either version 3 of the License, or (at your
# option) any later version. This program is distributed WITHOUT ANY
# WARRANTY; see the LICENSE file, or <https://www.gnu.org/licenses/>.
"""Structured document trees and delimited tables."""

import html
import json
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QColor
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QFrame, QHeaderView, QLineEdit, QTableWidget,
    QTableWidgetItem, QTreeWidget, QTreeWidgetItem,
)

from qv.preview import views


def _show_json_tree(host, path: str, doc: dict, max_nodes):
    colours = host._code_colours()
    mode = host.RENDERED_MODES[host.current_kind]
    shell = host._make_shell(host._file_icon(path), (mode, "Source"), mode)
    shell.mode_changed.connect(lambda m: host._set_mode(path, m))
    try:
        size = views.human_size(os.path.getsize(path))
    except OSError:
        size = None
    root = doc.get("tree")
    top = doc.get("top", 0)
    shell.bar.set_stats([
        ("Nodes", f"{doc.get('nodes', 0):,}"),
        ("Depth", doc.get("depth")),
        ("Top-level " + ("keys" if root and root[0] == "object" else "items"),
         f"{top:,}"),
        ("Format", doc["format"]) if doc.get("format") else ("Valid", "✓ Yes", host.theme["ok"]),
        ("Size", size),
    ])
    if doc.get("truncated"):
        shell.banner.show_message(
            f"Only the first {max_nodes:,} nodes are in the "
            "tree.", "info")

    tree = QTreeWidget()
    tree.setColumnCount(3)
    tree.setHeaderHidden(True)
    tree.setFrameShape(QFrame.NoFrame)
    tree.setUniformRowHeights(True)
    tree.setAnimated(False)
    tree.setIndentation(18)
    header = tree.header()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
    header.setSectionResizeMode(1, QHeaderView.Stretch)
    header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
    mono = QFont("monospace")
    mono.setStyleHint(QFont.Monospace)
    mono.setPointSizeF(max(tree.font().pointSizeF() - 0.5, 8))
    bold = QFont(mono)
    bold.setBold(True)
    faint = QColor(host.theme["text_faint"])
    key_colour = QColor(colours["key"])
    levels = [QColor(colours[k]) for k in ("key", "number", "string", "boolean")] if host._preview_settings["data_depth"] == "on" else []

    def scalar_text(t, value):
        if t == "string":
            return json.dumps(value, ensure_ascii=False)
        if t == "null":
            return "null"
        if t == "boolean":
            return "true" if value else "false"
        return str(value)

    matches = {}
    sibling_values = {}
    keys = []

    def add(parent, node, path_parts, level):
        t, key, value, count, children = (node + [None] * 5)[:5]
        if t not in host.JSON_TYPE_LABEL:
            return None
        label = "root" if key is None else (
            f"{key}" if isinstance(key, int) else str(key))
        item = QTreeWidgetItem(parent)
        if isinstance(key, str):
            keys.append((key.casefold(), item))
        item.setText(0, f"{label}:" if key is not None else label)
        item.setFont(0, bold)
        item.setForeground(0, levels[level % len(levels)] if levels else
                           key_colour if isinstance(key, str) else faint)
        if t in ("object", "array"):
            unit = "key" if t == "object" else "item"
            preview = ""
            if t == "object" and children:
                preview = ", ".join(str(c[1]) for c in children[:4])
                if count > 4:
                    preview += "…"
            elif t == "array" and children and all(
                    c[0] not in ("object", "array") for c in children[:4]):
                preview = ", ".join(scalar_text(c[0], c[2])
                                    for c in children[:4])
                if count > 4:
                    preview += "…"
            item.setText(1, f"{views.plural(count or 0, unit)}"
                         + (f"   {preview}" if preview else ""))
            item.setForeground(1, faint)
        else:
            text = scalar_text(t, value)
            item.setText(1, text if len(text) < 300 else text[:300] + "…")
            item.setForeground(1, QColor(colours.get(t, host.theme["text"])))
        item.setFont(1, mono)
        matches.setdefault(host.JSON_TYPE_LABEL[t], []).append(item)
        matches.setdefault(f"Level {level}" if level < 3 else "Level 3+", []).append(item)
        item.setText(2, host.JSON_TYPE_LABEL[t])
        item.setForeground(2, faint)
        item.setTextAlignment(2, Qt.AlignRight | Qt.AlignVCenter)
        here = path_parts + ([key] if key is not None else [])
        item.setData(0, Qt.UserRole, (t, here, level, count, value))
        for child in children or []:
            if isinstance(child, list):
                if len(child) > 2 and child[0] == "number" and type(child[2]) in (int, float):
                    sibling_values.setdefault(id(item), []).append((item.childCount(), child[2]))
                add(item, child, here, level + 1)
        return item

    top_item = add(tree, root, [], 0) if isinstance(root, list) else None
    if top_item is not None:
        if doc.get("nodes", 0) <= 400:
            tree.expandAll()
        else:
            top_item.setExpanded(True)
            for i in range(min(top_item.childCount(), 50)):
                top_item.child(i).setExpanded(
                    top_item.child(i).childCount() <= 12)
        tree.setCurrentItem(top_item)
        if doc.get("documents", 0) > 1:
            from PySide6.QtWidgets import QComboBox
            selector = QComboBox()
            selector.setAccessibleName("YAML Document")
            selector.addItem("All Documents")
            selector.addItems([f"Document {i+1}" for i in range(top_item.childCount())])

            def choose(index):
                for i in range(top_item.childCount()):
                    top_item.child(i).setHidden(index > 0 and i != index - 1)
                tree.setCurrentItem(top_item.child(index - 1) if index else top_item)

            selector.currentIndexChanged.connect(choose)
            shell.bar.add_control(selector)
    from qv.preview.visuals import json_tabs
    tabs = json_tabs(tree, doc, host.theme, shell.inspector)
    shell.set_body(tabs)
    from qv.preview import data_views
    data_views.split_source(shell, doc, host._preview_settings)
    host._json_tree = tree

    insp = shell.inspector
    by_type = doc.get("by_type") or {}
    by_level = doc.get("by_level") or {}

    from PySide6.QtWidgets import QTabWidget

    from qv.desktop.settings_ui import SearchCombo

    if top_item is None:
        host._path_actions(insp, path)
        return
    insp.section("Overview")
    overview = SearchCombo(objectName="overview")
    overview.setAccessibleName("Jump to Top-Level Item")
    overview.setSizeAdjustPolicy(SearchCombo.AdjustToMinimumContentsLengthWithIcon)
    overview.addItem("$  ·  Root")
    overview.addItems([top_item.child(i).text(0)[:-1] for i in range(top_item.childCount())])
    insp._add(overview)

    def reveal(item):
        if doc.get("documents", 0) > 1:
            selector.setCurrentIndex(0)
        if isinstance(tabs, QTabWidget):
            tabs.setCurrentWidget(tree)
        tree.setCurrentItem(item)
        item.setExpanded(True)
        tree.scrollToItem(item)
        tree.setFocus()

    overview.activated.connect(lambda index: reveal(top_item.child(index - 1) if index else top_item))

    if keys and not doc.get("sensitive_source"):
        search = insp._add(QLineEdit(objectName="keySearch", placeholderText="Find Key"))
        search.setAccessibleName("Find Key")
        search.setClearButtonEnabled(True)

        def find_key(step):
            query = search.text().casefold()
            if not query:
                return
            found = [item for key, item in keys if query in key]
            if not found:
                host.notify("No matching key in the loaded tree")
                return
            current = tree.currentItem()
            index = found.index(current) + step if current in found else (0 if step > 0 else -1)
            reveal(found[index % len(found)])
            search.setFocus()

        search.returnPressed.connect(lambda: find_key(1))
        navigation = insp.file_actions([("Previous Key", lambda: find_key(-1)),
                                        ("Next Key", lambda: find_key(1))])
        for button in navigation.values():
            button.setEnabled(False)
            search.textChanged.connect(lambda query, b=button: b.setEnabled(bool(query)))

    def next_node(label):
        nodes = matches.get(label)
        if not nodes:
            metrics[label].setChecked(False)
            host.notify("No matching nodes in the loaded tree")
            return
        current = tree.currentItem()
        index = nodes.index(current) + 1 if current in nodes else 0
        target = nodes[index % len(nodes)]
        if target is current:
            metrics[label].setChecked(True)
        reveal(target)

    def select(item):
        if doc.get("sensitive_source") and tabs.currentWidget() is not tree:
            overview.setCurrentIndex(0)
            shell.status.set_parts(["Waterfall"])
            insp.note("Select the Tree tab to inspect raw request data.")
            return
        data = item.data(0, Qt.UserRole) if item is not None else None
        if not data:
            return
        t, parts, level, count, value = data
        selector = "$" + "".join(
            f"[{p}]" if isinstance(p, int) else (
                f".{p}" if str(p).isidentifier() else
                "[" + json.dumps(p, ensure_ascii=False) + "]")
            for p in parts)
        ancestors = [item]
        while ancestors[-1].parent() is not None:
            ancestors.append(ancestors[-1].parent())
        ancestors.reverse()
        overview.setCurrentIndex(top_item.indexOfChild(ancestors[1]) + 1 if parts else 0)
        labels = ["$"] + [f"[{p}]" if isinstance(p, int) else str(p) or '""' for p in parts]
        insp.node_path(labels, selector, lambda i: reveal(ancestors[i]),
                       lambda: host._copy_text(selector, "Copied"))
        insp.kv("Type", host.JSON_TYPE_LABEL.get(t, t))
        if t in ("object", "array"):
            insp.kv("Keys" if t == "object" else "Items", f"{count:,}")
        else:
            insp.kv("Value", scalar_text(t, value),
                    colours.get(t))
        insp.kv("Level", level)
        parent = item.parent()
        if parent is not None:
            size = parent.data(0, Qt.UserRole)[3] or parent.childCount()
            insp.kv("Siblings", f"{size - 1:,}")
            if t == "number" and size == parent.childCount():
                from statistics import mean

                index = parent.indexOfChild(item)
                numbers = [n for i, n in sibling_values.get(id(parent), ()) if i != index]
                if numbers:
                    insp.note(f"min {min(numbers):.5g} · avg {mean(numbers):.5g} · max {max(numbers):.5g}")
        actions = []
        if parts and isinstance(parts[-1], str):
            actions.append(("Copy Key", lambda: host._copy_text(parts[-1], "Key copied")))
        if t == "object" and item.childCount():
            label = "Copy Keys" if count == item.childCount() else "Copy Shown Keys"
            actions.append((label, lambda: host._copy_text(
                "\n".join(item.child(i).text(0)[:-1] for i in range(item.childCount())), "Keys copied")))
        elif t not in ("object", "array"):
            text = value if t == "string" else scalar_text(t, value)
            label = "Copy Excerpt" if t == "string" and text.endswith("…") else "Copy Value"
            actions.append((label, lambda: host._copy_text(text, "Copied")))
        insp.file_actions(actions)
        for name, button in metrics.items():
            button.setChecked(name in (host.JSON_TYPE_LABEL[t], f"Level {level}" if level < 3 else "Level 3+"))
        crumbs = " › ".join(["$"] + [str(p) for p in parts])
        shell.status.set_parts([html.escape(crumbs)], [doc.get("format") or "Valid JSON"])

    refresh = insp.dynamic_section("Selection", select)
    metrics = {}
    charted = sum(by_type.values()) > 2  # a value and its holder compare nothing
    if charted:
        insp.section("Value Types", hint="Select a type to jump to the next matching node")
        metrics.update(insp.value_types(
            [(label, by_type[k]) for k, label in host.JSON_TYPE_LABEL.items() if by_type.get(k)],
            on_select=next_node))
        insp.section("Node Levels", hint="Select a depth to jump to the next matching node")
        levels = {}
        for lv, n in by_level.items():
            try:
                lv = int(lv)
            except ValueError:
                continue
            name = f"Level {lv}" if lv < 3 else "Level 3+"
            levels[name] = levels.get(name, 0) + n
        metrics.update(insp.bars(sorted(levels.items()), on_select=next_node, categories=True))
        for button in metrics.values():
            button.setCheckable(True)
    total = sum(by_type.values())
    details = [("Null Ratio", f"{by_type.get('null', 0) / total:.1%}")] if total else []
    host._path_actions(insp, path, details=details)

    tree.currentItemChanged.connect(lambda cur, _prev: refresh(cur))
    if doc.get("sensitive_source"):
        tabs.currentChanged.connect(lambda _: refresh(tree.currentItem()))
    refresh(tree.currentItem())
    tree.setFocus()


def _show_csv_table(host, path: str, doc: dict):
    names = [str(n) for n in doc.get("names") or []]
    rows = doc.get("rows") or []
    columns = [c if isinstance(c, dict) else {} for c in doc.get("columns") or []]
    numeric = [c.get("type") in ("Integer", "Decimal") for c in columns[:len(names)]]
    modes = ("Table", "Chart", "Source") if rows and any(numeric) else ("Table", "Source")
    shell = host._make_shell(host._file_icon(path), modes, "Table")
    shell.mode_changed.connect(lambda m: host._set_mode(path, m))
    try:
        size = views.human_size(os.path.getsize(path))
    except OSError:
        size = None
    total = doc.get("row_count", len(rows))
    shell.bar.set_stats([
        ("Rows", f"{total:,}"),
        ("Columns", f"{len(names):,}"),
        ("Delimiter", doc.get("delimiter")),
        ("Header", "Row 1" if doc.get("header") else "None"),
        ("Size", size),
    ])
    if doc.get("truncated"):
        shell.banner.show_message(
            f"Showing the first {len(rows):,} of {total:,} rows. Column "
            "statistics describe those rows.", "info")

    table = QTableWidget(len(rows), len(names))
    header = views.StatHeader(host.theme, names, columns, table)
    table.setHorizontalHeader(header)
    table.setHorizontalHeaderLabels(names)
    table.setFrameShape(QFrame.NoFrame)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setTabKeyNavigation(False)  # arrows move between cells; Tab leaves
    table.findChild(QAbstractButton).setAccessibleName("Row Numbers")
    table.setShowGrid(False)
    table.setWordWrap(False)
    table.verticalHeader().setDefaultSectionSize(26)
    table.verticalHeader().setMinimumWidth(36)
    table.verticalHeader().setDefaultAlignment(Qt.AlignRight | Qt.AlignVCenter)
    table.setStyleSheet(
        f"QTableWidget {{ background-color: {host.theme['bg']};"
        f" color: {host.theme['text_dim']}; border: none;"
        f" gridline-color: {host.theme['line']}; }}"
        f"QTableWidget::item {{ padding: 0 8px; }}"
        f"QHeaderView::section:vertical {{ color: {host.theme['text_muted']};"
        f" background-color: {host.theme['bg']}; border: none;"
        f" border-bottom: 1px solid {host.theme['line']};"
        f" border-right: 1px solid {host.theme['line']}; padding: 0 6px; }}"
        f"QTableCornerButton::section {{ background-color: {host.theme['bg']};"
        f" border: none; border-right: 1px solid {host.theme['line']};"
        f" border-bottom: 1px solid {host.theme['line']}; }}")
    for r, row in enumerate(rows):
        if not isinstance(row, list):
            continue
        for c in range(min(len(row), len(names))):
            item = QTableWidgetItem(str(row[c]))
            if c < len(numeric) and numeric[c]:
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            table.setItem(r, c, item)
    table.resizeColumnsToContents()
    for c in range(len(names)):
        wide = 180 if c < len(columns) and columns[c].get("type") == "Date" else 130
        table.setColumnWidth(c, min(max(table.columnWidth(c), wide), 320))
    from qv.preview import data_views
    data_views.decorate(table, columns, host._preview_settings)
    shell.set_body(table)
    # Open wide enough for every column; the screen still caps it.
    wide = sum(table.columnWidth(c) for c in range(table.columnCount())) + 60 + shell.side_width
    if wide > host._panel_size.width() - 48:
        host.set_panel_size(wide, host._panel_size.height() - 96)
    data_views.split_source(shell, doc, host._preview_settings)
    if "Chart" in modes:
        data_views.add_chart(shell, table, numeric)

    insp = shell.inspector

    def describe(col: int):
        if not 0 <= col < len(names):
            return
        st = columns[col] if col < len(columns) else {}
        insp.clear()
        insp.section("Column", f"{col + 1} of {len(names)}")
        insp.big(names[col], header.summary(col))
        data_views.table_controls(insp, table, col)
        if st.get("empty") and st.get("filled"):
            filled, empty = st["filled"], st["empty"]
            insp.ratio("Filled", "Empty", filled, filled + empty)
        insp.kv("Filled", f"{st.get('filled', 0):,}")
        if st.get("empty"):
            insp.kv("Empty", f"{st['empty']:,}", host.theme["warn"])
        insp.kv("Unique", f"{st.get('unique', 0):,}")
        kind = st.get("type")
        if kind in ("Integer", "Decimal"):
            insp.kv("Minimum", views.short_number(st.get("min")))
            insp.kv("Maximum", views.short_number(st.get("max")))
            insp.kv("Mean", views.short_number(st.get("mean")))
        elif kind == "Date":
            insp.kv("Earliest", views.short_date(st.get("min")))
            insp.kv("Latest", views.short_date(st.get("max")))
        elif st.get("top"):
            insp.kv("Length", f"{st.get('min_len', 0)} to "
                    f"{st.get('max_len', 0)} characters")
        data_views.column_distribution(insp, table, col, st)
        data_views.column_types(insp, table, columns[:len(names)])
        insp.section("File")
        insp.kv("Delimiter", doc.get("delimiter"))
        insp.kv("Header row", "Yes" if doc.get("header") else "No")
        insp.kv("Rows", f"{total:,}")
        host._path_actions(insp, path)

    def moved(row, col, _pr=None, _pc=None):
        if col != _pc:
            if col >= 0 and table.isColumnHidden(col):
                table.showColumn(col)
                table.frozen.pin(table.frozen.count)
            describe(col)
        means = []
        st = columns[col] if 0 <= col < len(columns) else {}
        if "mean" in st:
            means.append(f"Mean <b>{html.escape(views.short_number(st['mean']))}</b>")
        shell.status.set_parts(
            [f"<b>{total:,}</b> rows",
             f"Row {row + 1:,}, <b>{html.escape(names[col])}</b>"
             if 0 <= col < len(names) else ""], means)

    table.currentCellChanged.connect(moved)
    header.sectionClicked.connect(lambda c: table.setCurrentCell(
        max(table.currentRow(), 0), c))
    if rows and names:
        table.setCurrentCell(0, 0)
    else:
        moved(0, 0)
    table.setFocus()
