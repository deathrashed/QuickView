"""Interactive views of bounded samples returned by the preview worker."""

import bisect
import math

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import (
    QHeaderView,
    QLabel,
    QSlider,
    QStyledItemDelegate,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qv.desktop import theme as palette


def tracked(image, profile):
    if not profile:
        return image
    if (
        not isinstance(profile, list)
        or len(profile) > 4001
        or any(
            not isinstance(row, list)
            or len(row) != 4
            or any(
                not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v) > 1e9
                for v in row
            )
            for row in profile
        )
    ):
        return image
    view = QWidget()
    layout = QVBoxLayout(view)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(image, 1)
    marker = image.scene().addEllipse(
        -11, -11, 22, 22, QPen(QColor("white"), 3), QColor(palette.AMBER)
    )
    cursor = image.scene().addLine(0, 710, 0, 870, QPen(QColor("white"), 2))
    slider = QSlider(Qt.Horizontal)
    slider.setObjectName("elevationTracker")
    slider.setAccessibleName("Elevation Along Route")
    slider.setRange(0, len(profile) - 1)
    label = QLabel()
    label.setAlignment(Qt.AlignCenter)
    layout.addWidget(slider)
    layout.addWidget(label)

    def update(index):
        distance, height, x, y = profile[index]
        marker.setPos(x, y)
        cursor.setPos(40 + 1120 * distance / max(profile[-1][0], 1e-12), 0)
        label.setText(f"{distance:.2f} km   ·   {height:.0f} m")
        slider.setAccessibleDescription(label.text())

    slider.valueChanged.connect(update)
    update(0)
    return view


def _waterfall(rows, accent):
    tree = QTreeWidget()
    tree.setHeaderLabels(["Method", "Status", "Host and Path", "Duration", "Timeline"])
    tree.setRootIsDecorated(True)
    tree.setAccessibleName("Request Waterfall")
    tree.setObjectName("dataTree")
    tree.setAlternatingRowColors(True)
    end = 1
    colours = {"Blocked": palette.STONE, "DNS": palette.TURBO, "Connect": palette.AMBER,
               "TLS": palette.BLAZE, "Send": palette.ORANGE, "Wait": palette.SCARLET, "Receive": palette.GOLD}
    for start, duration, method, status, path, details, *timing in rows[:1000]:
        if not all(
            isinstance(n, (float, int)) and 0 <= n < 1e15 for n in (start, duration)
        ):
            continue
        item = QTreeWidgetItem(tree, [method, status, path, f"{duration:g} ms", ""])
        item.setToolTip(2, path.replace("<", "&lt;"))
        item.setToolTip(4, details)
        child = QTreeWidgetItem(item, [details])
        child.setFirstColumnSpanned(True)
        child.setToolTip(0, details)
        phases = []
        for label, value in (timing[0][:7] if timing else []):
            if label in colours and type(value) in (int,float) and 0<value<=1e12:
                phases.append((label, value))
                part=QTreeWidgetItem(item,[label,"","",f"{value:g} ms"])
                part.setForeground(0, QColor(colours[label]))
        item.setData(4, Qt.UserRole, (start, duration, phases))
        end = max(end, start + duration)

    class Bar(QStyledItemDelegate):
        def paint(self, painter, option, index):
            super().paint(painter, option, index)
            timing = index.data(Qt.UserRole)
            if not timing:
                return
            start, duration, phases = timing
            rect = option.rect.adjusted(2, 5, -2, -5)
            width = rect.width()
            if width > 1:
                rect.setLeft(rect.left() + round((width - 2) * start / end))
                rect.setWidth(max(2, round(width * duration / end)))
                painter.fillRect(rect, QColor(accent))
                total = max(duration,sum(value for _,value in phases))
                left,elapsed=rect.left(),0
                width=rect.width()
                for label,value in phases:
                    elapsed+=value
                    rect.setRight(left+round(width*elapsed/total)-1)
                    painter.fillRect(rect,QColor(colours[label]))
                    rect.setLeft(rect.right()+1)

    tree.currentItemChanged.connect(
        lambda item, _: item.setExpanded(True) if item and not item.parent() else None)
    tree.setItemDelegateForColumn(4, Bar(tree))
    if tree.topLevelItemCount():
        tree.setCurrentItem(tree.topLevelItem(0))
    for i in (0, 1, 3):
        tree.header().setSectionResizeMode(i, QHeaderView.ResizeToContents)
    tree.header().setStretchLastSection(False)
    for i in (2, 4):
        tree.header().setSectionResizeMode(i, QHeaderView.Stretch)
    return tree


def map_details(inspector, doc, layer=0):
    if "features" in doc:
        inspector.kv("Features", doc["features"])
    layers = doc.get("layers", [])
    if layers and 0 <= layer < len(layers):
        inspector.kv("Layer" if doc.get("kind") == "GeoPackage" else "Track", layers[layer])
    for key, value in doc["rows"]:
        if key in ("Distance", "Points", "Segments", "Lowest", "Highest", "Ascent",
                   "Descent", "Duration", "Date Line", "Features", "Coordinates",
                   "Zoom", "Columns", "Rows"):
            inspector.kv(key, value)


def _status_links(inspector, tabs, waterfall):
    groups = {}
    for i in range(waterfall.topLevelItemCount()):
        item = waterfall.topLevelItem(i)
        status = item.text(1)
        group = status[0] + "xx" if len(status) == 3 and status.isdigit() and status[0] in "12345" else "Other"
        groups.setdefault(group, []).append(item)

    def jump(group):
        items = groups[group]
        current = waterfall.currentItem()
        while current and current.parent():
            current = current.parent()
        index = items.index(current) + 1 if current in items else 0
        tabs.setCurrentWidget(waterfall)
        waterfall.setCurrentItem(items[index % len(items)])
        waterfall.scrollToItem(waterfall.currentItem())
        waterfall.setFocus()

    inspector.section("Response Status", hint="Jump to the next request in a status group")
    colours = {"4xx": palette.ORANGE, "5xx": palette.SCARLET}
    inspector.stack([
        (group, len(items), str(len(items)), colours.get(group, palette.STONE))
        for group, items in sorted(groups.items())
    ], on_select=jump)


def _selector(inspector, name, label, choices):
    from qv.desktop.settings_ui import SearchCombo

    picker = SearchCombo(objectName=name)
    picker.setAccessibleName(label)
    picker.setSizeAdjustPolicy(SearchCombo.AdjustToMinimumContentsLengthWithIcon)
    picker.addItems(choices)
    inspector._add(picker)
    return picker


def _array_sample(inspector, tabs, doc):
    from statistics import mean

    from qv.preview import views

    # Reuse the bounded, sanitised header tree, including non-finite values.
    root = doc["tree"]
    arrays = [root] if doc["format"] == "NPY" else root[4][1][4][:100]
    if not arrays:
        return
    # Validate every member before handing control to the picker callback.
    records = []
    for array in arrays:
        fields = {child[1]: child for child in array[4]}
        shape = [n[2] for n in fields["Shape"][4]]
        order = fields["Order"][2]
        dtype = fields["Data Type"][2]
        sample = [n[2] for n in fields["Sample"][4][:32]] if "Sample" in fields else []
        if (len(shape) > 64 or any(type(n) is not int or not 0 <= n < 2**64 for n in shape)
                or order not in ("C", "Fortran") or not isinstance(dtype, str)
                or any(type(v) is int and not -(2**63) <= v < 2**64 for v in sample)
                or len(sample) > math.prod(shape)):
            return
        records.append((shape, order, dtype, sample))
    table = QTreeWidget(objectName="dataTree")
    table.setAccessibleName("Array Sample")
    table.setRootIsDecorated(False)
    table.setAlternatingRowColors(True)
    table.setColumnCount(3)
    table.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
    table.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
    table.setColumnWidth(2, 150)
    table.setItemDelegateForColumn(2, views.MeterDelegate(inspector.theme, table))
    table.headerItem().setToolTip(2, "Absolute value relative to the largest magnitude in this sample")
    tabs.addTab(table, "Sample")

    def populate(index):
        if not 0 <= index < len(records):
            return
        tabs.setCurrentWidget(table)
        table.clear()
        shape, order, dtype, sample = records[index]
        inspector.kv("Shape", " × ".join(map(str, shape)) or "Scalar")
        inspector.kv("Data Type", dtype)
        inspector.kv("Order", order)
        total = math.prod(shape)
        empty = "Header Only" if total else "Empty Array"
        table.setHeaderLabels(["Index", "Value" if sample else empty, "Magnitude"])
        inspector.kv("Sample", f"{len(sample)} of {total:,}" if sample or not total else "Header Only")
        numbers = [v for v in sample if type(v) in (int, float) and math.isfinite(v)]
        peak = max(map(abs, numbers), default=0)
        table.setColumnHidden(2, not numbers)
        if numbers and len(numbers) != len(sample):
            inspector.kv("Finite Values", f"{len(numbers)} of {len(sample)}")
        if len(numbers) > 1:
            inspector.kv("Sample Min", min(numbers))
            inspector.kv("Sample Mean", mean(numbers))
            inspector.kv("Sample Max", max(numbers))
        for offset, value in enumerate(sample):
            coords = []
            for size in reversed(shape) if order == "C" else shape:
                offset, coord = divmod(offset, size)
                coords.append(coord)
            if order == "C":
                coords.reverse()
            item = QTreeWidgetItem(table, [str(coords), str(value)])
            if type(value) in (int, float) and math.isfinite(value):
                fraction = abs(value) / peak if peak else 0
                item.setData(2, views.FRACTION_ROLE, fraction)
                item.setData(2, views.WARN_ROLE, bool(peak and abs(value) == peak))
                item.setText(2, f"{fraction:.0%}")

    if doc["format"] == "NPZ":
        inspector.section("Arrays", f"{len(arrays)} of {root[4][0][2]}")
        picker = _selector(inspector, "arraySelector", "Array", [a[1] for a in arrays])
        picker.currentIndexChanged.connect(inspector.dynamic_section("Array", populate))
    else:
        inspector.section("Array")
    populate(0)


def json_tabs(tree, doc, theme, inspector):
    from qv.artcraft.ui import _preview_pixmap
    from qv.preview.views import ImageView, PreviewTabs

    tabs = PreviewTabs(theme)
    try:
        if doc.get("map"):
            data = doc["map"]
            image = ImageView(_preview_pixmap(data["image_b64"]), "", theme)
            tabs.addTab(tracked(image, data.get("profile")), "Map")
            inspector.section("Map")
            map_details(inspector, data)
        elif doc.get("format") in ("NPY", "NPZ"):
            _array_sample(inspector, tabs, doc)
            if not tabs.count():
                return tree
        elif doc.get("waterfall"):
            waterfall = _waterfall(doc["waterfall"], theme["accent"])
            tabs.addTab(waterfall, "Waterfall")
            _status_links(inspector, tabs, waterfall)
        elif doc.get("translations"):
            matrix = doc["translations"]
            coverage = QTreeWidget()
            coverage.setHeaderLabels(matrix["headers"][:40])
            coverage.setRootIsDecorated(False)
            coverage.setObjectName("dataTree")
            coverage.setAlternatingRowColors(True)
            for row in matrix["rows"][:1000]:
                QTreeWidgetItem(coverage, row[:40])
            coverage.setSortingEnabled(True)
            coverage.resizeColumnToContents(0)
            from qv.preview.data_views import progress

            tabs.addTab(coverage, "Translations")
            inspector.section("Translation Coverage")
            languages = _selector(inspector, "languageSelector", "Language", matrix["headers"][1:40])
            bar = progress("Translated", 0, coverage.topLevelItemCount())

            def update(i):
                if i < 0:
                    return
                bar.setValue(sum(
                    row[i + 1] == "Translated"
                    for row in matrix["rows"][:1000] if len(row) > i + 1
                ))
                tabs.setCurrentWidget(coverage)
                coverage.setCurrentItem(coverage.currentItem() or coverage.topLevelItem(0), i + 1)
                coverage.scrollTo(coverage.currentIndex())

            def select_column(current, _previous):
                if current.column() > 0:
                    languages.setCurrentIndex(current.column() - 1)

            coverage.selectionModel().currentColumnChanged.connect(select_column)
            languages.currentIndexChanged.connect(update)
            if languages.count():
                inspector._add(bar)
                update(0)
            else:
                languages.setEnabled(False)
                inspector.note("No languages in this sample")
        elif not doc.get("sensitive_source"):
            return tree
    except (KeyError, ValueError, TypeError, IndexError, OverflowError, AttributeError):
        if not doc.get("sensitive_source"):
            return tree
    if not tabs.count():
        empty = QLabel("No requests to display. The tree and source may contain sensitive data.")
        empty.setAlignment(Qt.AlignCenter)
        empty.setWordWrap(True)
        tabs.addTab(empty, "Waterfall")
    tabs.addTab(tree, "Tree")
    return tabs


def _time(stamp):
    parts = stamp.replace(",", ".").split(":")
    if len(parts) not in (2, 3) or not 0 <= float(parts[-1]) < 60 or not 0 <= int(parts[-2]) < 60:
        raise ValueError("Invalid timestamp")
    ms = round(
        1000
        * (
            float(parts[-1])
            + int(parts[-2]) * 60
            + (int(parts[0]) * 3600 if len(parts) == 3 else 0)
        )
    )
    if not 0 <= ms < 2**31:
        raise ValueError("Invalid timestamp")
    return ms


def cue_timeline(table, shell, settings):
    slider = QSlider(Qt.Horizontal)
    slider.setAccessibleName("Subtitle Timeline")
    slider.setObjectName("cueTimeline")
    slider.setSingleStep(100)
    slider.setPageStep(1000)
    slider.setMinimumWidth(140)
    timings = []
    problems = {}
    for index in range(table.topLevelItemCount()):
        item = table.topLevelItem(index)
        try:
            start, end = _time(item.text(0)), _time(item.text(1))
        except (ValueError, OverflowError):
            problems[index] = "Invalid Time"
            continue
        if start >= end:
            problems[index] = "Invalid Duration"
        else:
            item.setData(0, Qt.UserRole, start)
            timings.append((start, index, end))
    timings.sort()
    slider.setEnabled(bool(timings))
    slider.setRange(0, max((t[2] for t in timings), default=0))

    def seek(ms):
        if timings:
            i = max(0, bisect.bisect_right(timings, (ms, math.inf)) - 1)
            with QSignalBlocker(table):
                table.setCurrentItem(table.topLevelItem(timings[i][1]))

    def select(item):
        if item and item.data(0, Qt.UserRole) is not None:
            with QSignalBlocker(slider):
                slider.setValue(item.data(0, Qt.UserRole))

    slider.valueChanged.connect(seek)
    table.currentItemChanged.connect(select)
    shell.bar.add_control(slider)
    return slider, _cue_checks(table, timings, problems, settings, shell.theme["accent"])


def _cue_checks(table, timings, problems, settings, shell_accent):
    from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSpinBox

    pane = QWidget()
    layout = QVBoxLayout(pane)
    layout.setContentsMargins(0, 0, 0, 0)
    row = QHBoxLayout()
    layout.addLayout(row)
    layout.addWidget(table, 1)
    table.setHeaderLabels(["Start", "End", "Dialogue", "Checks"])
    table.header().setStretchLastSection(False)
    table.header().setSectionResizeMode(2, QHeaderView.Stretch)
    table.header().setSectionResizeMode(3, QHeaderView.ResizeToContents)
    speed = QSpinBox()
    speed.setObjectName("subtitleSpeed")
    speed.setAccessibleName("Reading Speed in Characters Per Second")
    speed.setRange(5, 60)
    speed.setValue(settings.get("subtitle_cps", 20))
    speed.setSuffix(" cps")
    gap = QSpinBox()
    gap.setAccessibleName("Long Gap in Seconds")
    gap.setRange(1, 120)
    gap.setValue(settings.get("subtitle_gap", 10))
    gap.setPrefix("Gap > ")
    gap.setSuffix(" s")
    count = QLabel()
    button = QPushButton("Next Issue")
    button.setObjectName("openBtn")
    row.setContentsMargins(8, 4, 8, 0)
    row.addWidget(count)
    row.addStretch()
    for control in (speed, gap, button):
        row.addWidget(control)
    issues = []

    def check():
        last = 0
        notes = problems.copy()
        for start, index, end in timings:
            flags = []
            if start < last:
                flags.append("Overlap")
            elif last and start - last > 1000 * gap.value():
                flags.append(f"Gap {(start-last)/1000:g} s")
            last = max(last, end)
            cps = len(table.topLevelItem(index).text(2).strip()) * 1000 / (end - start)
            if cps > speed.value():
                flags.append(f"{cps:.1f} cps")
            notes[index] = " · ".join(flags)
        issues.clear()
        for i in range(table.topLevelItemCount()):
            item = table.topLevelItem(i)
            item.setText(3, notes[i])
            if notes[i]:
                issues.append(i)
            item.setForeground(3, QColor(shell_accent) if notes[i] else table.palette().text())
        count.setText(f"{len(issues)} flagged")
        button.setEnabled(bool(issues))

    def jump():
        if issues:
            index = table.indexOfTopLevelItem(table.currentItem())
            target = issues[bisect.bisect_right(issues, index) % len(issues)]
            table.setCurrentItem(table.topLevelItem(target))

    button.clicked.connect(jump)
    speed.valueChanged.connect(check)
    gap.valueChanged.connect(check)
    check()
    return pane
