# QuickView — a Quick Look style file previewer for KDE Plasma.
# Copyright (C) 2026 Mustapha Alioglou
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the
# Free Software Foundation, either version 3 of the License, or (at your
# option) any later version. This program is distributed WITHOUT ANY
# WARRANTY; see the LICENSE file, or <https://www.gnu.org/licenses/>.
"""Archive member trees, flat listings and selection details."""

import os
import shutil

from PySide6.QtCore import Qt, QMimeDatabase
from PySide6.QtGui import QIcon, QColor
from PySide6.QtWidgets import QFrame, QHeaderView

from qv.desktop import theme
from qv.preview import archive_options, views


def _show_archive_widget(host, path: str, listing: dict, entries: list, guess_mime):
    """Stats, a tree (or flat list) of members, and an inspector."""
    rows = []
    for entry in entries:
        if not isinstance(entry, (list, tuple)) or not entry:
            continue
        name = entry[0]
        if not isinstance(name, str) or not name.strip("/"):
            continue
        size = entry[1] if len(entry) > 1 and isinstance(entry[1], int) else None
        is_dir = bool(entry[2]) if len(entry) > 2 else name.endswith("/")
        packed = entry[3] if len(entry) > 3 and isinstance(entry[3], int) else None
        enc = bool(entry[4]) if len(entry) > 4 else False
        rows.append((name, size, is_dir, packed, enc))
    try:
        archive_size = os.path.getsize(path)
    except OSError:
        archive_size = 0
    solid = bool(listing.get("solid"))
    has_packed = not solid and any(
        r[3] is not None for r in rows if not r[2])
    files = [r for r in rows if not r[2]]
    total = listing.get("total") or sum(r[1] or 0 for r in files)
    known_size = any(r[1] is not None for r in files) or not files
    exact = listing.get("count_exact", True)
    encrypted = sum(1 for r in files if r[4])
    unusual = []
    if has_packed:
        for name, size, _d, packed, _e in files:
            if (size and packed and size >= host.ARCHIVE_RATIO_MIN_SIZE
                    and size / packed >= host.ARCHIVE_RATIO_WARN):
                unusual.append((name, size, packed))
    unusual.sort(key=lambda u: -u[1] / u[2])
    host._archive_data = {
        "path": path, "rows": rows, "has_packed": has_packed,
        "folders": views.archive_folders(rows),
        "unusual": {u[0] for u in unusual},
        "encrypted": {r[0] for r in files if r[4]},
    }

    mime = host.mime_db.mimeTypeForFile(path)
    icon = theme.file_icon(path, mime.name()) or QIcon.fromTheme(mime.iconName())
    if icon.isNull():
        icon = QIcon.fromTheme("package-x-generic", host._file_icon(path))
    shell = host._make_shell(icon, () if listing.get("locked") else ("Tree", "Flat List"),
                             getattr(host, "_archive_mode", "Tree"))
    if host._archive_data["folders"] is None:
        shell.set_mode_enabled("Tree", False)
        shell.banner.show_message("Too many nested folders for Tree. Showing the flat list.")
    count = listing.get("count", len(rows))
    fmt = listing.get("format") or os.path.splitext(path)[1].lstrip(".").upper()
    shell.bar.set_stats([
        ("Items", f"{count:,}" if exact else f"{count:,}+"),
        ("Packed", views.human_size(archive_size)),
        ("Expanded", (None if not known_size else views.human_size(total) if exact
                      else "over " + views.human_size(total))),
        ("Encrypted", views.plural(encrypted, "entry") if encrypted else None,
         host.theme["warn"]),
        ("Format", fmt),
    ])
    if unusual:
        name, size, packed = unusual[0]
        shell.banner.show_message(
            f"{os.path.basename(name)} expands to {views.human_size(size)} "
            f"from {views.human_size(packed)} ({size / packed:,.0f} : 1). "
            "Files like this can fill a disk when extracted. "
            "Quick View does not extract the archive automatically.",
            "warn", f"{len(unusual) - 1} more" if len(unusual) > 1 else "")
    elif total and archive_size and total / archive_size >= host.ARCHIVE_RATIO_WARN \
            and total >= 100 * host.ARCHIVE_RATIO_MIN_SIZE:
        shell.banner.show_message(
            f"This archive expands to {views.human_size(total)} from "
            f"{views.human_size(archive_size)} "
            f"({total / archive_size:,.0f} : 1). Quick View does not extract the archive automatically.",
            "warn")
    shell.mode_changed.connect(host._set_archive_mode)

    left = [f"<b>{count:,}</b> items"]
    if encrypted:
        left.append(f"{encrypted:,} encrypted")
    if unusual:
        left.append(views.plural(len(unusual), "unusual ratio"))
    if listing.get("truncated"):
        left.append(f"first {len(rows):,} listed")
    right = [f"<b>{views.human_size(total)}</b> expanded"] if known_size else []
    saved = None
    if archive_size and total:
        right.append(f"{views.human_size(archive_size)} packed")
        if exact and not listing.get("truncated") and all(r[1] is not None for r in files):
            saved = max(0.0, 1 - archive_size / total) * 100
            right.append(f"<b>{saved:.1f}%</b> saved")
    shell.status.set_parts(left, right)

    insp = shell.inspector
    if notice := archive_options.volume_notice(path):
        insp.note(notice)
    if listing.get("locked"):
        shell.banner.show_message("This archive is locked. Unlock it to read the file list.")
        unlock = shell.bar.add_button("Unlock", "Unlock Archive")
        unlock.clicked.connect(lambda: archive_options.unlock_listing(host, path, mime.name()))
        return
    kinds = {r[0]: views.category_of(r[0], guess_mime(r[0])) for r in files}
    if files and shutil.which("ark") and "Extract To…" not in host._preview_settings["disabled_actions"].split("|"):
        extract = shell.bar.add_button("Extract…", "Extract To…")
        extract.setIcon(theme.icon("archive", host.theme["text"]))
        extract.setFixedWidth(extract.fontMetrics().horizontalAdvance(extract.text()) + 45)
        extract.clicked.connect(lambda: host._launch(["ark", "--dialog", "%f"], path))
    filters = archive_options.controls(host, listing, kinds)
    host._add_browse(filters)

    def select_member(member):
        if filters.types or filters.name.text():
            filters.reset()
        for item in host._iter_tree(host._archive_tree):
            if item.data(0, Qt.UserRole) == member:
                host._archive_tree.setCurrentItem(item)
                host._archive_tree.scrollToItem(item)
                host._archive_tree.setFocus()
                return item

    if manifest := listing.get("manifest"):
        insp.section(manifest["title"])
        for key, value in manifest["facts"][:6]:
            insp.kv(key, value)
        if manifest["member"] in kinds:
            insp.file_actions([
                ("Select Manifest", lambda: select_member(manifest["member"])),
                ("Preview Manifest", lambda: host._open_member(select_member(manifest["member"]))),
            ])
    insp.section("Expanded Size")
    sub = f"from {views.human_size(archive_size)} packed"
    if saved is not None:
        sub += f", {saved:.1f}% saved"
    insp.big(views.human_size(total) if known_size else "Unknown", sub, saved=saved or None)
    if files:
        metrics = ["Count"]
        if all(row[1] is not None for row in files):
            metrics.insert(0, "Expanded")
        if has_packed and all(row[3] is not None for row in files):
            metrics.insert(0, "Packed")
        by_cat = {}
        for name, size, _d, packed, _e in files:
            amounts = by_cat.setdefault(kinds[name], [0] * len(metrics))
            for i, metric in enumerate(metrics):
                amounts[i] += {"Packed": packed, "Expanded": size, "Count": 1}[metric]
        insp.section("Contents", "listed" if listing.get("truncated") else "",
                     hint="Compare categories and filter the listing")
        insp.contents(by_cat, filters.chips, metrics)

        def selection(item):
            if item is None:
                insp.note("No matching entries.")
                return
            member = item.data(0, Qt.UserRole)
            insp.kv("Path" if member else "Folder", member or item.text(0))
            if item.text(1):
                insp.kv("Expanded", item.text(1))
            if item.text(2):
                insp.kv("Packed", item.text(2))
            if member:
                insp.kv("Type", kinds[member])
                if member in host._archive_data["encrypted"]:
                    insp.kv("Encrypted", "Yes", host.theme["warn"])
                insp.file_actions([
                    ("Copy Entry Path", lambda: host._copy_text(member, "Path copied")),
                    ("Preview Entry", lambda: host._open_member(item)),
                ])
            else:
                insp.kv("Items", f"{item.childCount():,}")

        host._archive_data["selection_changed"] = insp.dynamic_section("Selected Entry", selection)
    largest = sorted((row for row in files if row[1]), key=lambda row: -row[1])[:5]
    if largest:
        insp.section("Largest Files", "listed" if listing.get("truncated") else "expanded")
        ranked = []
        for name, size, _, packed, _enc in largest:
            ratio = f"  ·  {size / packed:.1f}×" if has_packed and packed else ""
            ranked.append((host._file_icon(name), name, views.human_size(size) + ratio,
                           lambda member=name: select_member(member)))
        insp.items(ranked)
    insp.section("Archive")
    if total and archive_size:
        insp.kv("Ratio", f"{'' if exact else '≥ '}{total/archive_size:.2f} : 1")
    insp.kv("Format", ", ".join(x for x in (fmt, listing.get("method")) if x))
    if solid:
        insp.kv("Solid", "Yes")
    if "zip64" in listing:
        insp.kv("ZIP64", "Yes" if listing["zip64"] else "No")
    insp.kv("Entries", f"{count:,}" if exact else f"{count:,}+")
    insp.kv("Files", f"{len(files):,}")
    if encrypted:
        insp.kv("Encrypted", f"{encrypted:,}", host.theme["warn"])
    if listing.get("comment"):
        insp.kv("Comment", listing["comment"].strip())
    insp.kv("Read with", listing.get("tool") or "—")
    insp.card("Double-click or press Enter on a file to preview it. "
              "It opens in a private temporary copy. "
              "Nothing is extracted next to the archive.")
    host._path_actions(insp, path)
    host._build_archive_body()


def _set_archive_mode(host, mode: str):
    host._archive_mode = mode
    data = getattr(host, "_archive_data", None)
    if data and data["path"] == host.current_path and host._shell is not None:
        host.close_find()
        item = host._archive_tree.currentItem()
        if item and (member := item.data(0, Qt.UserRole)):
            host._archive_return = (host.current_path, member)
        host._build_archive_body()


def _build_archive_body(host):
    data = host._archive_data
    path, rows, has_packed = data["path"], data.get("filtered", data["rows"]), data["has_packed"]
    flat = host._shell.current_mode == "Flat List"
    tree = views.FolderTree(priority=(1, 2, 3) if has_packed else (1,))
    tree.setColumnCount(4)
    tree.setHeaderLabels(["Name", "Size", "Packed", "Saved"])
    tree.setFrameShape(QFrame.NoFrame)
    tree.setUniformRowHeights(True)
    tree.setAnimated(False)
    tree.setRootIsDecorated(not flat)
    tree.setItemDelegateForColumn(3, views.MeterDelegate(host.theme, tree))
    header = tree.header()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(0, QHeaderView.Stretch)
    header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
    header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
    header.setSectionResizeMode(3, QHeaderView.Fixed)
    header.resizeSection(3, 170)
    if not has_packed:
        tree.setColumnHidden(2, True)
        tree.setColumnHidden(3, True)

    folder_icon = host._file_icon(path, True)
    icons = {}
    lock = QIcon.fromTheme("object-locked")
    SIZE, PACKED = Qt.UserRole + 3, Qt.UserRole + 4
    nodes = {}

    def folder(parts: tuple):
        if not parts or flat:
            return tree.invisibleRootItem()
        node = nodes.get(parts)
        if node is None:
            node = views.SortItem(folder(parts[:-1]), [parts[-1]])
            node.setIcon(0, folder_icon)
            node.setData(0, views.DIR_ROLE, True)
            node.setData(0, SIZE, 0)
            node.setData(0, PACKED, 0)
            nodes[parts] = node
        return node

    for name, size, is_dir, packed, enc in rows:
        label = data.get("labels", {}).get(name, name)
        parts = (label,) if flat else tuple(p for p in label.split("/") if p not in ("", "."))
        if not parts:
            continue
        if is_dir:
            if not flat:
                folder(parts)
            continue
        if not flat and parts in data["folders"]:
            continue
        item = views.SortItem(folder(parts[:-1]), [parts[-1]])
        item.setData(0, Qt.UserRole, name)
        item.setData(0, SIZE, size or 0)
        item.setData(0, PACKED, packed if packed is not None else (size or 0))
        key = host.mime_db.mimeTypeForFile(parts[-1], QMimeDatabase.MatchExtension).name()
        if key not in icons:
            icons[key] = host._file_icon(parts[-1])
        item.setIcon(0, lock if enc and not lock.isNull() else icons[key])
        if enc:
            item.setToolTip(0, "Encrypted")
            item.setForeground(0, QColor(host.theme["warn"]))
        if size is None:
            item.setData(0, SIZE, None)

    unusual = data["unusual"]

    def fill(item) -> tuple:
        if item.childCount():
            size = packed = 0
            known = True
            for i in range(item.childCount()):
                s_, p_, k_ = fill(item.child(i))
                size += s_
                packed += p_
                known = known and k_
            item.setData(0, SIZE, size)
            item.setData(0, PACKED, packed)
            item.setToolTip(0, f"{item.childCount()} items")
        size = item.data(0, SIZE)
        packed = item.data(0, PACKED)
        known = size is not None
        item.setData(1, views.SORT_ROLE, size or 0)
        item.setData(2, views.SORT_ROLE, packed or 0)
        if size:
            item.setData(3, views.SORT_ROLE, 1 - (packed or 0) / size)
        item.setText(1, views.human_size(size) if known else "")
        item.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
        if has_packed and known:
            item.setText(2, views.human_size(packed))
            item.setTextAlignment(2, Qt.AlignRight | Qt.AlignVCenter)
            item.setForeground(2, QColor(host.theme["text_faint"]))
            if size:
                saved = 1 - packed / size
                name = item.data(0, Qt.UserRole)
                if name in unusual:
                    item.setText(3, f"{size / max(packed, 1):,.0f} : 1")
                    item.setData(3, views.WARN_ROLE, True)
                    item.setData(3, views.FRACTION_ROLE, 1.0)
                    for col in (0, 1):
                        item.setForeground(col, QColor(host.theme["warn"]))
                elif saved <= 0 and not item.childCount():
                    item.setText(3, "Stored")
                    item.setData(3, views.FRACTION_ROLE, 0.0)
                else:
                    pct = max(saved, 0) * 100
                    item.setText(3, f"{pct:.1f}%" if 99 < pct < 100 else f"{pct:.0f}%")
                    item.setData(3, views.FRACTION_ROLE, max(saved, 0))
        return size or 0, packed or 0, known

    root = tree.invisibleRootItem()
    for i in range(root.childCount()):
        fill(root.child(i))
    header.setSortIndicator(0, Qt.AscendingOrder)
    tree.setSortingEnabled(True)
    if len(rows) <= 200 and not flat:
        tree.expandAll()
    # Enter reaches open_externally (a window shortcut outranks the
    # tree); a double-click arrives here. Folders expand on their own.
    tree.itemDoubleClicked.connect(lambda item, _col: host._open_member(item))
    if tree.topLevelItemCount():
        tree.setCurrentItem(tree.topLevelItem(0))
    host._shell.set_body(tree)
    host._archive_tree = tree
    # Back from a member lands on the entry it was opened from.
    back = host._archive_return
    host._archive_return = None
    if back and back[0] == path:
        for item in host._iter_tree(tree):
            if item.data(0, Qt.UserRole) == back[1]:
                tree.setCurrentItem(item)
                tree.scrollToItem(item)
                break
    if refresh := data.get("selection_changed"):
        tree.currentItemChanged.connect(lambda item, _: refresh(item))
        refresh(tree.currentItem())
    tree.setFocus()


def _iter_tree(tree):
    stack = [tree.invisibleRootItem()]
    while stack:
        node = stack.pop()
        for i in range(node.childCount()):
            child = node.child(i)
            yield child
            stack.append(child)
