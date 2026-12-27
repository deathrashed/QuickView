# QuickView — a Quick Look style file previewer for KDE Plasma.
# Copyright (C) 2026 Mustapha Alioglou
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the
# Free Software Foundation, either version 3 of the License, or (at your
# option) any later version. This program is distributed WITHOUT ANY
# WARRANTY; see the LICENSE file, or <https://www.gnu.org/licenses/>.
"""Folder listings, filters, thumbnails and scan results."""

import logging
import os
import shutil
import stat
from string import Template
import time

from PySide6.QtCore import Qt, QSize, QMimeDatabase
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHeaderView, QLabel, QTreeWidget, QTreeWidgetItem,
    QTreeWidgetItemIterator, QVBoxLayout, QWidget, QListWidget, QListWidgetItem,
)

from qv.desktop import config, theme
from qv.documents import extra_formats
from qv.preview import gallery, gauges, navigation, views
from qv.preview import layout as preview_layout

log = logging.getLogger("quickview")


def show_folder(host, path: str, scanner_factory, thread_pool, guess_mime, friendly_time):
    try:
        entries, hidden = host._list_folder(path)
    except OSError as exc:
        host.show_message(str(exc))
        return
    listed = entries[:host.FOLDER_MAX_LISTED]
    folders = sum(1 for e in entries if e[1])

    kinds = {}
    for name, is_dir, _size, _mtime in entries:
        ext = os.path.splitext(name)[1].lstrip(".").upper()
        if not is_dir and ext and len(ext) <= 5:
            kinds[ext] = kinds.get(ext, 0) + 1
    top_kinds = ", ".join(k for k, _n in sorted(
        kinds.items(), key=lambda kv: -kv[1])[:3])
    try:
        modified = friendly_time(os.stat(path).st_mtime)
    except OSError:
        modified = ""

    if host._preview_settings["folder_remember"] == "on":
        host._folder_mode, host._folder_zoom = gallery.layout(path, host._preview_settings)
    enabled = {mode for mode in gallery.MODES if host._preview_settings["folder_view_" + mode.lower()] == "on"}
    chart_modes = [mode for mode in gallery.LEVEL_VIEWS if mode in enabled]
    chart_mode = next(iter(chart_modes), None)
    if host._folder_mode in gallery.LEVEL_VIEWS and chart_modes:
        if host._folder_mode in chart_modes:
            chart_mode = host._folder_mode
        host._folder_mode = "Sunburst"
    if chart_modes:
        enabled.add("Sunburst")
        enabled.discard("Icicle")
    modes = tuple(mode for mode in gallery.MODES if mode in enabled) or ("Grid",)
    if host._folder_mode != "Auto" and host._folder_mode not in modes:
        default = host._preview_settings["folder_mode"].title()
        if default in gallery.LEVEL_VIEWS and chart_modes:
            if default in chart_modes:
                chart_mode = default
            default = "Sunburst"
        host._folder_mode = default if default == "Auto" or default in modes else modes[0]
    mode = host._folder_mode
    photos = [name for name, directory, *_ in listed
              if not directory and guess_mime(name).startswith("image/")
              and not config.sensitive(name, host._preview_settings)]
    if mode == "Auto":
        files = sum(not entry[1] for entry in listed)
        mode = "Grid" if len(photos) * 2 > files else "List"
        if mode not in modes:
            mode = modes[0]
    shell = host._make_shell(host._file_icon(path, True), modes, mode)
    if extra_formats._repository_root(path):
        extra_formats.repository_toggle(host, shell, path)
    stats = [("Items", f"{len(entries):,}"), ("Folders", f"{folders:,}"),
             ("Size", "…"), ("Kinds", top_kinds or "—"),
             ("Modified", modified)]
    shell.bar.set_stats(stats)
    shell.mode_changed.connect(lambda m: host._set_folder_mode(path, m))

    status_left = [f"<b>{len(entries):,}</b> items",
                   views.plural(folders, "folder")]
    if hidden:
        status_left.append(f"{views.plural(hidden, 'hidden item')} not listed")
    if len(entries) > len(listed):
        status_left.append(f"first {len(listed):,} listed")
    host._folder_entries = (path, listed, stats, status_left)
    host._folder_status = (status_left, [])
    host._show_folder_status()
    host._zoom_bar(shell.zoom, (50, 200), host._folder_zoom, host._zoom_folder)
    gallery.controls(host, shell, host._preview_settings, photos, chart_modes, chart_mode)

    from qv.preview import history, listing

    host._folder_memory = history.visit(path, entries, host._preview_settings)

    def filter_folder():
        if host._shell is shell:
            mode = shell.current_mode
            if mode in ("Treemap", "Sunburst"):
                host._show_folder_listing()
            else:
                host._set_folder_mode(path, mode)

    shell.file_types = {name: views.category_of(name, guess_mime(name), directory)
                        for name, directory, *_ in listed}
    shell.nested_types = {}
    shell.filters = navigation.FileFilters(host, set(shell.file_types.values()), filter_folder)
    shell.search = listing.FolderSearch(shell)

    def searched():
        if host._shell is shell and shell.current_mode not in ("Treemap", "Sunburst"):
            shell.filters.refresh()

    shell.search.finished.connect(searched)
    shell.filters.deep.setVisible(True)
    shell.set_pills(navigation.FilterPills(shell.filters, host.theme))
    if listed:
        host._add_browse(shell.filters)
    else:
        shell.filters.hide()
    host._build_folder_body(path)
    host._folder_inspector(path, None)

    scanner = scanner_factory(path)
    scanner.done.connect(host._folder_scanned)
    host._folder_scan = scanner
    thread_pool.globalInstance().start(scanner.run)


def _show_folder_listing(host):
    modes = host._shell.available_modes
    for mode in ("List", *modes):
        if mode in modes and mode not in ("Treemap", "Sunburst"):
            host._shell.activate_mode(mode)
            return
    host.notify("Enable a folder listing in Settings to search files.")


def _add_browse(host, filters):
    key = config.secondary_key(host._preview_settings, "Ctrl+B") if host.isWindow() else ""
    host._shell.browse = navigation.BrowsePopup(host._shell, filters, key)


def _set_folder_mode(host, path: str, mode: str):
    host._folder_mode = mode
    if host.current_path == path and host._shell is not None:
        host._shell.set_mode(mode)
        if host._folder_view is not None:
            host._folder_select = host._folder_item_path(host._folder_view.currentItem())
        host._build_folder_body(path)


def _build_folder_body(host, path: str, preview_request):
    if preview := getattr(host._folder_view, "preview", None) or getattr(host._shell, "file_preview", None):
        preview.stop()
    _p, listed, _stats, _left = host._folder_entries
    shell = host._shell
    if host._thumb_job is not None:
        host._thumb_job.cancel()
        host._thumb_job = None
    if host._find_op == "local":
        host.close_find()
    if shell._side is not shell.inspector:
        legend = shell._side
        shell.set_side(shell.inspector)
        legend.deleteLater()
    hierarchical = shell.current_mode == "Sunburst"
    chart = hierarchical or shell.current_mode == "Treemap"
    shell.zoom.setVisible(not chart)
    if hierarchical:
        from qv.preview.sunburst import Sunburst
        view = Sunburst(lambda name: host._open_folder_child(os.path.join(path, name)),
                        host.theme, icicle=shell.chart_layout.currentText() == "Linear")
        shell.set_side(view.legend)
        if host._folder_sizes is not None:
            view.set_sizes(host._folder_sizes, host._folder_levels)
    elif chart:
        view = navigation.TreeMap(lambda name: host._open_folder_child(os.path.join(path, name)), host.theme)
        if host._folder_sizes is not None:
            view.set_sizes(host._folder_sizes)
    else:
        view = host._folder_items(path, host._filtered_folder_entries())
    if shell.current_mode == "Filmstrip":
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        from qv.preview.filmstrip import FilmPreview
        preview = view.preview = FilmPreview(host, view)
        layout.addWidget(preview, 1)
        layout.addWidget(view)
        shell.set_body(body)
    else:
        shell.set_body(view)
        if not chart and host._preview_settings["folder_preview"] == "on":
            navigation.FolderPeek(view, preview_request(host), host._preview_settings["media_artwork"] == "on", shell)
        elif not hierarchical and host._preview_settings["hover_previews"] == "on":
            navigation.FolderPeek(view, preview_request(host), host._preview_settings["media_artwork"] == "on")
    if chart:
        host._folder_view = None
        return
    if view.currentItem() is None and (
        view.topLevelItemCount() if isinstance(view, QTreeWidget)
        else view.count()
    ):
        view.setCurrentItem(view.topLevelItem(0) if isinstance(
            view, QTreeWidget) else view.item(0))
    host._folder_view = view
    if shell.search.isActive() or not listed:
        hidden = next((part for part in _left if "hidden" in part), "")
        note = (QLabel("Searching…", objectName="folderSearch") if shell.search.isActive() else
                QLabel("\n".join(filter(None, ("This folder is empty.", hidden))), objectName="emptyFolder"))
        note.setAlignment(Qt.AlignCenter)
        note.setAttribute(Qt.WA_TransparentForMouseEvents)
        views.set_theme_style(note, Template("color: $text_faint; font-size: 14px; background: transparent;"),
                              host.theme)
        QVBoxLayout(view.viewport()).addWidget(note)
    view.setSelectionMode(QAbstractItemView.ExtendedSelection)
    view.itemSelectionChanged.connect(host._show_folder_status)
    host._zoom_folder(host._folder_zoom)
    view.setFocus()


def _filtered_folder_entries(host, guess_mime):
    path, listed, _stats, _left = host._folder_entries
    shell = host._shell
    query = shell.filters.name.text().casefold()
    types, suffixes = shell.filters.types, shell.filters.suffixes
    if suffixes or query and shell.filters.deep.isChecked():
        listed = shell.search.run(path, query, host.show_hidden_files(),
                                  host._preview_settings["folder_hide"], suffixes)
        for name, directory, *_ in listed:
            shell.file_types[name] = views.category_of(name, guess_mime(name), directory)
    else:
        shell.search.cancel()
    if query or types:
        listed = [entry for entry in listed if query in entry[0].casefold()
                  and (not types or shell.file_types[entry[0]] in types
                       or not types.isdisjoint(shell.nested_types.get(entry[0], ())))]
    if shell.filters.ages:
        listed = [entry for entry in listed if host._matches_folder_age(path, entry)]
    for key, (low, high) in shell.filters.ranges.items():
        column = {"Size": 2, "Date": 3}[key]
        listed = [entry for entry in listed
                  if not entry[1] and entry[column] is not None and low <= entry[column] <= high]
    return listed


def _range_sliders(host, insp, listed):
    """Drag to keep only the files of a size or date."""
    def stamp(value):
        return time.strftime("%d %b %Y", time.localtime(value))

    kinds = {}
    for key, column, shown in (("Size", 2, views.human_size), ("Date", 3, stamp)):
        values = sorted({entry[column] for entry in listed if not entry[1] and entry[column] is not None})
        if len(values) > 2:  # two files need no slider
            kinds[key] = (values, shown)
    if not kinds:
        return
    insp.section("Range", hint="Drag to filter the files in this folder")
    filters = host._shell.filters

    def draw(key):
        values, shown = kinds[key]
        slider = None

        def changed(picked):
            label = f"{shown(picked[0])} – {shown(picked[1])}" if picked else ""
            focused = slider.hasFocus()
            filters.set_range(key, picked, label)
            if focused:  # rebuilding the listing takes the keyboard
                slider.setFocus()

        slider = gauges.RangeSlider(values, shown, host.theme, changed, filters.ranges.get(key))
        filters.changed.connect(lambda s=slider: host._sync_range(s, key, filters))
        insp._add(slider)

    insp.breakdown("Range By", tuple(kinds), draw)


def _sync_range(slider, key, filters):
    import shiboken6

    if shiboken6.isValid(slider) and key not in filters.ranges:
        slider.reset()


def _folder_trend(host, insp, path, scan):
    total, changed = scan["total"], scan["changed"]
    week = sum(changed[:7])
    insp.section("Size Over Time", hint="By each file's modified date, over twelve weeks")
    points = [total - sum(changed[:days]) for days in range(len(changed) - 1, -1, -1)]
    label = f"{views.human_size(total)}, {views.human_size(week)} changed this week"
    insp.note(label)
    insp._add(gauges.Trend(points, host.theme, label))
    try:
        disk = shutil.disk_usage(path)
    except OSError:
        return
    for name, part, colour in (("Disk Used", disk.used / disk.total if disk.total else 0, theme.SCARLET),
                               ("This Folder", min(1, total / disk.used) if disk.used else 0, theme.ORANGE),
                               ("This Week", week / total if total else 0, theme.AMBER)):
        insp._add(insp.meter_row(name, f"{part:.0%}", part, colour=colour)[0])


def _matches_folder_age(host, folder, entry):
    scan = host._folder_scan_data
    filters = host._shell.filters
    full = os.path.join(folder, entry[0])
    if entry[1]:
        totals = scan["folder_totals"].get(full)
        facets = totals[3] if totals else ()
    else:
        facet = scan["file_facets"].get(full)
        facets = (facet,) if facet else ()
    return any(age in filters.ages and (not filters.types or kind in filters.types)
               for age, kind in facets)


def _folder_items(host, path, listed, guess_mime, friendly_time, *, nested_tree=False):
    # Resolve theme icons and translated labels once per MIME type in this view.
    types = {}

    def file_info(name, is_dir):
        if not is_dir and name.lower().endswith((".zsh", ".fish", ".bash")):
            language = name.rsplit(".", 1)[1].title()
            return host._file_icon("script.sh"), language + " Script", False
        mime = None if is_dir else host.mime_db.mimeTypeForFile(name, QMimeDatabase.MatchExtension)
        key = "inode/directory" if is_dir else mime.name()
        cache_key = (key, None if is_dir else theme.file_icon(name, key))
        if cache_key not in types:
            types[cache_key] = (host._file_icon(name, is_dir), "Folder" if is_dir else mime.comment(),
                          key.startswith("image/"))
        return types[cache_key]

    def repository(folder):
        return (host._preview_settings["project_preview"] == "on" and not config.sensitive(folder, host._preview_settings)
                and not os.path.islink(folder) and extra_formats._repository_root(folder))

    back = None
    if not nested_tree:
        back, host._folder_select = host._folder_select, None
    if nested_tree or host._shell.current_mode in ("List", "Tree"):
        is_tree = nested_tree or host._shell.current_mode == "Tree"
        show_totals = is_tree and not nested_tree
        view = views.FolderTree()
        columns = ["Name", "Size", "Kind", "Modified"]
        if show_totals:
            columns.append("Items")
        view.setColumnCount(len(columns))
        view.setItemDelegateForColumn(1, views.SizeBarDelegate(host.theme, view))
        view.setProperty("foldersFirst", host._preview_settings["folders_first"] == "on")
        view.setHeaderLabels(columns)
        view.folder_totals = show_totals
        view.setRootIsDecorated(is_tree)
        view.setUniformRowHeights(True)
        view.setAnimated(False)
        view.setFrameShape(QFrame.NoFrame)
        header = view.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for col in range(1, len(columns)):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)

        from qv.preview.listing import matcher

        pinned = matcher(host._preview_settings["folder_pin"])

        def add_entries(parent, base_path, items_list):
            for name, is_dir, size, mtime in items_list:
                icon, kind, _ = file_info(name, is_dir)
                item = views.SortItem(parent, [
                    name, views.human_size(size) if size is not None else "",
                    kind, friendly_time(mtime) if mtime else ""])
                item.setData(0, views.DIR_ROLE, is_dir)
                item.setData(0, views.PIN_ROLE, pinned(os.path.basename(name)))
                item.setData(1, views.SORT_ROLE, size or 0)
                item.setData(2, views.SORT_ROLE, kind.lower())
                item.setData(3, views.SORT_ROLE, mtime or 0)
                item.setIcon(0, icon)
                full = os.path.join(base_path, name)
                if is_dir and repository(full):
                    from qv.documents.project_view import git_icon
                    item.setIcon(2, git_icon())
                    item.setText(2, "Git Repository")
                item.setData(0, Qt.UserRole, full)
                if show_totals and is_dir:
                    host._set_folder_row_total(item)
                if name.startswith(".") and host._preview_settings["dim_hidden"] == "on":
                    item.setForeground(0, QColor(host.theme["text_faint"]))
                item.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
                item.setForeground(2, QColor(host.theme["text_faint"]))
                item.setForeground(3, QColor(host._age_tint(mtime)))
                if is_tree and is_dir:
                    placeholder = QTreeWidgetItem(item, [""])
                    placeholder.setData(0, Qt.UserRole, None)
                if parent is view and full == back:
                    view.setCurrentItem(item)

        add_entries(view, path, listed)
        if is_tree:
            def expand_dir(item):
                if item.childCount() != 1 or item.child(0).data(0, Qt.UserRole) is not None:
                    return
                item.takeChild(0)
                subpath = item.data(0, Qt.UserRole)
                if not subpath or not os.path.isdir(subpath):
                    return
                try:
                    sub_entries, _ = host._list_folder(subpath, nested=True)
                except OSError:
                    return
                filters = getattr(host._shell, "filters", None)
                selected = filters.types if filters else ()
                if selected:
                    sub_entries = [entry for entry in sub_entries if entry[1]
                                   or views.category_of(entry[0], guess_mime(entry[0])) in selected]
                if filters and filters.ages:
                    sub_entries = [entry for entry in sub_entries if host._matches_folder_age(subpath, entry)]
                add_entries(item, subpath, sub_entries)
                host._set_size_bars(item)

            view.itemExpanded.connect(expand_dir)

        host._set_size_bars(view.invisibleRootItem())
        column = ("name", "size", "kind", "modified").index(host._preview_settings["folder_sort"])
        order = Qt.DescendingOrder if column in (1, 3) else Qt.AscendingOrder
        remembered = None if nested_tree else gallery.sort_memory(host.current_path, host._preview_settings)
        if remembered:
            column, order = remembered[0], Qt.SortOrder(remembered[1])
        header.setSortIndicator(column, order)
        if not nested_tree:
            folder = host.current_path
            header.sortIndicatorChanged.connect(lambda c, o: gallery.sort_memory(
                folder, host._preview_settings, (c, o.value)))
        if column == 0 and order == Qt.AscendingOrder:
            # Already sorted by name. Defer Qt's per-item comparisons to the first click.
            header.setSectionsClickable(True)
            header.setSortIndicatorShown(True)
            header.sortIndicatorChanged.connect(lambda: view.setSortingEnabled(True), Qt.SingleShotConnection)
        else:
            view.setSortingEnabled(True)
        view.itemDoubleClicked.connect(
            lambda item, _c: (
                None if (is_tree and item.data(0, views.DIR_ROLE))
                else host._open_folder_child(item.data(0, Qt.UserRole))))
    else:
        view = gallery.Gallery(host._shell.current_mode, host.theme, host._preview_settings)
        views.set_theme_style(view, Template(
            "QListView { padding: 8px; }"
            "QListView::item { border-radius: 8px; }"), host.theme)
        view.setFrameShape(QFrame.NoFrame)
        view.setTextElideMode(Qt.ElideMiddle)
        images = []
        for name, is_dir, size, mtime in listed:
            icon, _, image = file_info(name, is_dir)
            item = QListWidgetItem(icon, name)
            if name.startswith(".") and host._preview_settings["dim_hidden"] == "on":
                item.setForeground(QColor(host.theme["text_faint"]))
            item.setData(Qt.UserRole, os.path.join(path, name))
            details = ""
            if view.labels == "size" and size is not None:
                details = views.human_size(size)
            elif view.labels == "modified" and mtime:
                details = friendly_time(mtime)
            view.describe(item, name, details, is_dir)
            if is_dir and repository(item.data(Qt.UserRole)):
                item.setData(gallery.BADGE, "Git")
                item.setData(Qt.AccessibleDescriptionRole, "Git Repository")
            view.addItem(item)
            if item.data(Qt.UserRole) == back:
                view.setCurrentItem(item)
            if (image or (is_dir and view.covers)) and not config.sensitive(name, host._preview_settings):
                images.append((name, item))
        gallery.git_badges(view, path, host._preview_settings)
        view.itemDoubleClicked.connect(
            lambda item: host._open_folder_child(item.data(Qt.UserRole)))
        view.images = images[:host._preview_settings["thumbnail_limit"]]
        view.thumb_size = 0
    return view


def _zoom_folder(host, percent):
    host._folder_zoom = percent
    view = host._folder_view
    if isinstance(view, QListWidget):
        if view.strip:
            percent = host._shell.strip_zoom
        side = round(112 * percent / 100)
        view.zoom(side)
        # Load each thumbnail batch at most twice, even during a drag.
        size = 224 if percent > 100 else 112
        if view.images and size > view.thumb_size:
            if host._thumb_job is not None:
                host._thumb_job.cancel()
                host._thumb_job = None
            view.thumb_size = size
            host._load_folder_thumbs(host.current_path, view)
    else:
        side = round(16 * percent / 100)
        view.setIconSize(QSize(side, side))
        font = max(10, round(12 * percent / 100))
        views.set_theme_style(view, Template(f"QTreeView {{ font-size: {font}px; }}"), host.theme)
        if isinstance(view, views.FolderTree):
            view.fit_columns()
    if view.currentItem() is not None:
        view.scrollToItem(view.currentItem())


def _folder_item_path(host, item):
    if item is None:
        return None
    if isinstance(item, QTreeWidgetItem):
        return item.data(0, Qt.UserRole)
    return item.data(Qt.UserRole)


def _open_recent(host, folder):
    host._folder_back.append(host.current_path)
    host._lock_panel_size = True
    host.selection, host.sel_index = [folder], 0
    host.show_file(folder)


def _open_folder_child(host, target):
    if not target:
        return
    folder = os.path.dirname(target)
    if not host._folder_back or host._folder_back[-1] != folder:
        host._folder_back.append(folder)
    host._lock_panel_size = True
    host.selection = [target]
    host.sel_index = 0
    host.show_file(target)


def _thumb_icon(host, img: QImage, side: int) -> QIcon:
    """A thumbnail centred on a square, rounded canvas."""
    dpr = min(host.devicePixelRatioF() or 1.0, 256 / side)
    canvas = QPixmap(int(side * dpr), int(side * dpr))
    canvas.setDevicePixelRatio(dpr)
    canvas.fill(Qt.transparent)
    pix = QPixmap.fromImage(img).scaled(
        int(side * dpr), int(side * dpr), Qt.KeepAspectRatio,
        Qt.SmoothTransformation)
    pix.setDevicePixelRatio(dpr)
    w, h = pix.width() / dpr, pix.height() / dpr
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    from PySide6.QtGui import QPainterPath
    clip = QPainterPath()
    x, y = (side - w) / 2, (side - h) / 2
    clip.addRoundedRect(x, y, w, h, 6, 6)
    painter.setClipPath(clip)
    painter.drawPixmap(int(x), int(y), pix)
    painter.end()
    return QIcon(canvas)


def _load_folder_thumbs(host, path: str, view, sandbox_job, cache_key, cache_read, cache_write):
    """Cached thumbnails at once; the rest from one jailed batch."""
    side = view.thumb_size
    size = min(256, int(side * max(host.devicePixelRatioF(), 1.0)))
    missing = []
    for name, item in view.images:
        full = os.path.join(path, name)
        try:
            st = os.lstat(full)
            if stat.S_ISLNK(st.st_mode):
                continue
            # A folder's mtime does not track edits to existing children.
            key = None if stat.S_ISDIR(st.st_mode) else cache_key(
                full, st, size, size, "thumb" + str(host._preview_settings["thumbnail_quality"]))
        except OSError:
            continue
        data = cache_read(key) if key else None
        img = QImage.fromData(data) if data else QImage()
        if not img.isNull():
            view.thumbnail(host, item, img)
        else:
            missing.append((name, item, key))
    if not missing:
        return
    state = {"i": 0, "job": None}

    def on_frame(payload: bytes):
        if host._thumb_job is not state["job"] or host._folder_view is not view:
            return
        i = state["i"]
        state["i"] += 1
        if i >= len(missing) or payload == b"\0":
            return
        _name, item, key = missing[i]
        img = QImage.fromData(payload)
        if img.isNull():
            return
        if key:
            cache_write(key, payload)
        view.thumbnail(host, item, img)

    def on_done(ok: bool, error: str):
        if host._thumb_job is state["job"]:
            host._thumb_job = None
        if not ok:
            log.debug("folder thumbnails: %s", error[:200])

    state["job"] = host._thumb_job = sandbox_job(
        host.pool, path,
        {"op": "thumbs", "names": [m[0] for m in missing], "size": size,
         "quality": host._preview_settings["thumbnail_quality"], "covers": view.covers},
        on_frame, on_done, host,
    )


def show_hidden_files(settings):
    return settings["show_hidden"] == "on"


def _age_tint(host, mtime):
    """The age chips' colours, so a date reads the same in both places."""
    days = (time.time() - mtime) / 86400
    if not mtime or days >= 30:
        return host.theme["text_faint"]
    # Brightest is newest. No red: a fresh file is not a problem.
    return theme.AMBER if days < 1 else theme.ORANGE if days < 7 else theme.BLAZE


def _set_size_bars(parent):
    """Each row's bar is its share of the largest sibling."""
    rows = [parent.child(i) for i in range(parent.childCount())]
    sizes = [row.data(1, views.SORT_ROLE) or 0 for row in rows]
    top = max(sizes, default=0) or 1
    for row, size in zip(rows, sizes):
        if row.text(1):
            row.setData(1, views.FRACTION_ROLE, size / top)


def _set_folder_row_total(host, item):
    scan = host._folder_scan_data
    if scan is None:
        return
    totals = scan.get("folder_totals", {}).get(item.data(0, Qt.UserRole))
    if totals is None:
        return
    size, files, folders, _ = totals
    prefix = "" if scan["complete"] else "≥ "
    detail = f"{views.plural(files, 'file')} · {views.plural(folders, 'folder')}"
    if prefix:
        detail = f"Partial Scan · {detail}"
    for column, label, value in ((1, views.human_size(size), size), (4, f"{files + folders:,}", files + folders)):
        item.setText(column, prefix + label)
        item.setData(column, views.SORT_ROLE, value)
        item.setTextAlignment(column, Qt.AlignRight | Qt.AlignVCenter)
        item.setToolTip(column, detail)


def _folder_scanned(host, result: dict, age_bands):
    if (host._folder_scan is None or host.sender() is not host._folder_scan
            or result.get("path") != host.current_path or host._shell is None):
        return
    host._folder_scan = None
    host._folder_scan_data = result
    host._folder_sizes = result.get("sizes", {})
    host._folder_levels = result.get("levels", {})
    if host._shell.current_mode == "Sunburst":
        host._shell.body().set_sizes(host._folder_sizes, host._folder_levels)
    elif isinstance(host._shell.body(), navigation.TreeMap):
        host._shell.body().set_sizes(host._folder_sizes)
    elif result["folders"] and getattr(host._folder_view, "folder_totals", False):
        view = host._folder_view
        sorting = view.isSortingEnabled()
        if sorting:
            view.setSortingEnabled(False)
        iterator = QTreeWidgetItemIterator(view)
        while item := iterator.value():
            if item.data(0, views.DIR_ROLE):
                host._set_folder_row_total(item)
            iterator += 1
        host._set_size_bars(view.invisibleRootItem())
        iterator = QTreeWidgetItemIterator(view)
        while item := iterator.value():
            host._set_size_bars(item)
            iterator += 1
        if sorting:
            view.setSortingEnabled(True)
    path, _listed, stats, left = host._folder_entries
    size = views.human_size(result["total"])
    if not result["complete"]:
        size = "over " + size
    stats = [(c, size if c == "Size" else v) for c, v in stats]
    host._shell.bar.set_stats(stats)
    right = [f"<b>{size}</b> in total" if result["complete"] else f"Partial Scan · <b>{size}</b>"]
    if result["folders"]:
        right.insert(0, f"{views.plural(result['files'], 'file')} in "
                     f"{views.plural(result['folders'], 'folder')}")
    host._folder_status = (left, right)
    host._show_folder_status()
    host._shell.nested_types = result.get("nested_types", {})
    host._shell.filters.add_types(result["by_cat"])
    host._shell.filters.add_ages(band for band, count in zip(age_bands, result.get("ages", ())) if count)
    host._folder_inspector(path, result)
    if host._shell.filters.types and host._shell.nested_types and host._folder_view:
        host._shell.filters.refresh()


def _show_folder_status(host, friendly_time):
    """The folder's own counts, or the totals of a multiple selection."""
    if host._shell is None or host._folder_entries is None:
        return
    left, right = host._folder_status
    view = host._folder_view
    chosen = view.selectedItems() if isinstance(view, (QTreeWidget, QListWidget)) else []
    if len(chosen) > 1:
        size, times = 0, []
        totals = (host._folder_scan_data or {}).get("folder_totals", {})
        for item in chosen:
            full = host._folder_item_path(item)
            try:
                st = os.stat(full)
            except OSError:
                continue
            times.append(st.st_mtime)
            size += totals.get(full, (0,))[0] if stat.S_ISDIR(st.st_mode) else st.st_size
        left = [f"<b>{len(chosen):,}</b> selected", views.human_size(size)]
        if times:
            left.append(f"{friendly_time(min(times))} – {friendly_time(max(times))}")
    try:
        right = [*right, f"{views.human_size(shutil.disk_usage(host._folder_entries[0]).free)} free"]
    except OSError:
        pass
    host._shell.status.set_parts(left, right)


def _select_rows(host, rule):
    view = host._folder_view
    if not isinstance(view, (QTreeWidget, QListWidget)):
        return
    folder = host._folder_entries[0]
    wanted = {os.path.join(folder, e[0]) for e in host._filtered_folder_entries() if rule(e)}
    items = ([view.topLevelItem(i) for i in range(view.topLevelItemCount())]
             if isinstance(view, QTreeWidget) else [view.item(i) for i in range(view.count())])
    view.blockSignals(True)
    for item in items:
        item.setSelected(host._folder_item_path(item) in wanted)
    view.blockSignals(False)
    view.viewport().update()
    host._show_folder_status()


def _folder_inspector(host, path: str, scan, age_bands):
    insp = host._shell.inspector
    insp.clear()
    _p, listed, _stats, _left = host._folder_entries
    def opener(full):
        # A file deeper down opens with back pointing at its own folder.
        return lambda: host._open_folder_child(full)

    if scan and (scan.get("unreadable") or scan.get("broken_links") or not scan["complete"]):
        insp.section("Warnings")
        if scan.get("unreadable"):
            insp.kv("Unreadable Folders", f"{scan['unreadable']:,}")
        if scan.get("broken_links"):
            insp.kv("Broken Links", f"{scan['broken_links']:,}")
            insp.items([(None, os.path.relpath(full, path), "", opener(full)) for full in scan["broken"]])
        if not scan["complete"]:
            insp.note("Totals are partial: the scan did not read everything.")
    if scan is None:
        insp.section("Contents", "counting…")
        by_cat = {}
        for name, is_dir, size, _m in listed:
            cat = host._shell.file_types[name]
            s, n = by_cat.get(cat, (0, 0))
            by_cat[cat] = (s + (size or 0), n + 1)
    else:
        insp.section("Contents", hint="Compare categories by size or count and filter the listing")
        by_cat = scan["by_cat"]
    def contents(metric):
        if by_cat:
            insp.contents(by_cat, host._shell.filters.chips, ("Size", "Count"), metric)
        else:
            insp.note("This folder is empty.")

    pages = {"Kind": contents}
    if scan and scan.get("folder_totals"):
        inside = sorted(((folder, tally[0]) for folder, tally in scan["folder_totals"].items()
                         if os.path.dirname(folder) == scan["path"] and folder != scan["path"]),
                        key=lambda pair: -pair[1])[:8]
        if inside:
            def by_folder(metric):
                counts = scan["folder_totals"]
                rows = [(os.path.basename(folder), size if metric == "Size" else counts[folder][1],
                         views.human_size(size) if metric == "Size" else views.plural(counts[folder][1], "file"))
                        for folder, size in inside]
                rest = scan["total" if metric == "Size" else "files"] - sum(row[1] for row in rows)
                if rest > 0:
                    rows.append(("Elsewhere", rest, views.human_size(rest) if metric == "Size"
                                 else views.plural(rest, "file")))
                paths = {os.path.basename(folder): folder for folder, _ in inside}
                insp.stack([(*row, views.mark(views.CATEGORIES[i % len(views.CATEGORIES)][1], host.theme)) for i, row in enumerate(rows)],
                           on_select=lambda name: host._open_folder_child(paths.get(name)),
                           by_count=metric == "Count")

            pages["Folder"] = by_folder
    if scan and any(scan.get("ages", ())):
        counts, sizes = scan["ages"], scan["age_sizes"]
        colours = (theme.AMBER, theme.ORANGE, theme.BLAZE, host.theme["text_muted"])

        def age_bars(metric):
            amounts = sizes if metric == "Size" else counts
            insp.stack([(f"{name}  ·  {count:,}", amount,
                         views.human_size(size) if metric == "Size" else views.plural(count, "file"), colour)
                        for name, colour, count, size, amount in zip(age_bands, colours, counts, sizes, amounts)
                        if count], host._shell.filters.age_chips, by_count=metric == "Count")
            insp._section_layout.addWidget(gauges.Activity(scan["activity"], host.theme))

        pages["Age"] = age_bars
    if scan and scan.get("extensions"):
        def extensions(metric):
            col = int(metric == "Count")
            types = sorted(scan["extensions"].items(), key=lambda pair: -pair[1][col])
            rows = [(f"{suffix}  ·  {count:,}", (size, count)[col],
                     views.plural(count, "file") if col else views.human_size(size))
                    for suffix, (size, count) in types[:7]]
            rest = sum(pair[1][col] for pair in types[7:])
            if rest:
                rows.append(("Other", rest, views.plural(rest, "file") if col else views.human_size(rest)))
            filters = host._shell.filters
            filters.add_suffixes(suffix for suffix, _ in types[:7])
            insp.stack([(*row, views.mark(views.CATEGORIES[i % len(views.CATEGORIES)][1], host.theme)) for i, row in enumerate(rows)],
                       filters.suffix_chips, by_count=bool(col))

        pages["Type"] = extensions
    insp.overview(pages)
    host._range_sliders(insp, listed)
    if scan and scan.get("files"):
        host._folder_trend(insp, path, scan)

    if scan and scan.get("files"):
        insp.kv("Average Size", views.human_size(scan["total"] / scan["files"]))
        if scan.get("empty"):
            insp.kv("Empty Files", f"{scan['empty']:,}")

    if scan is None:
        insp._add(gauges.LoadingDots(f"Counting {len(listed):,} items and what is inside them…", host.theme,
                                     host._preview_settings["reduced_motion"] != "on"))
        insp._add(preview_layout.LoadingRows(host.theme))
    if scan and scan.get("project"):
        insp.section("Project Storage", hint="Storage grouped by directory name")
        insp.items([(None, group, views.human_size(size), None)
                    for group, size in sorted(scan["project"].items(), key=lambda row: -row[1])])
    if scan and scan["largest"]:
        insp.section("Largest Files")

        def ranks(scope):
            data = scan["source_rankings"] if scope == "Project Files" else scan
            entries = data["largest"]
            peak = entries[0][0] or 1
            rows = [((host._file_icon(full), os.path.relpath(full, path), views.human_size(size), opener(full)),
                     (size / peak, host.theme["text_muted"])) for size, full in entries]
            insp.ranking(rows)

        if scan.get("project") and scan.get("source_rankings", {}).get("largest"):
            insp.breakdown("Ranked Files", ("Project Files", "All Files"), ranks)
        else:
            ranks("All Files")
    _, changes = host._folder_memory
    if changes and any(changes.values()):
        insp.section("Since Last Visit")
        for label, names in changes.items():
            if not names:
                continue
            insp.kv(label, f"{len(names):,}")
            insp.items([(None, name, "", None if label == "Removed" else opener(os.path.join(path, name)))
                        for name in names[:5]])
    from qv.preview import launch
    clone, install = launch.project_actions(host, host._shell, path)
    host._path_actions(insp, path, scan, clone=clone)
    if install:
        target, command = install
        launch.install_controls(host, host._shell, target, command, command)
