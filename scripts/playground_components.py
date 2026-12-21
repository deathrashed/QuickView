"""Interactive component studies with synthetic QuickView data."""

from string import Template

from PySide6.QtCore import QDate, Qt, QTime, QTimer
from PySide6.QtGui import QColor, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFrame,
    QGridLayout,
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTimeEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qv.desktop import theme
from qv.preview import views

if __package__:
    from .playground_graphics import charts, effects
    from .playground_surfaces import ART, FILES, action, row
else:
    from playground_graphics import charts, effects
    from playground_surfaces import ART, FILES, action, row


def note(layout, text):
    label = QLabel(text, objectName="muted", wordWrap=True)
    label.setTextFormat(Qt.PlainText)
    layout.addWidget(label)
    return label


def metric(layout, text):
    label = QLabel(text, objectName="metric")
    layout.addWidget(label)
    return label


def choices(layout, names, changed, *, multiple=False):
    line = row(layout)
    buttons = []
    group = QButtonGroup(layout.parentWidget())
    group.setExclusive(not multiple)
    for name in names:
        b = QPushButton(name, checkable=True)
        group.addButton(b)
        if not multiple:
            b.setChecked(not buttons)
        b.clicked.connect(lambda checked, name=name: changed(name))
        buttons.append(b)
        line.addWidget(b)
    return buttons


def blueprint(table, select, number, callout, columns, density, selection, *, colours):
    grid = QTableWidget(0, 3)
    grid.setHorizontalHeaderLabels(["Name", "Type", "MB"])
    grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    grid.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
    grid.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
    grid.setColumnWidth(2, 138)
    grid.setItemDelegateForColumn(2, views.MeterDelegate(colours, grid))
    grid.verticalHeader().setDefaultSectionSize(44)
    grid.verticalHeader().hide()
    grid.setEditTriggers(QTableWidget.NoEditTriggers)
    grid.setSelectionBehavior(QTableWidget.SelectRows)
    grid.setAlternatingRowColors(True)
    grid.setShowGrid(False)
    grid.setMinimumHeight(190)
    table.addWidget(grid)
    note(table, "Click a column heading to sort.")
    note(select, "Include any of these file types. Clear all for every type.")
    chips = choices(select, KINDS, lambda _: refresh(), multiple=True)
    note(number, "Minimum file size")
    minimum = QSpinBox(
        suffix=" MB", maximum=1200, singleStep=100, accessibleName="Minimum Size"
    )
    number.addWidget(minimum)
    info = row(callout)
    result = metric(info, "")
    ring = views.Ring([], "", 82)
    ring.setObjectName("inventoryShare")
    ring.setAccessibleName("Share of Folder by Size")
    info.addWidget(ring)
    status = note(callout, "")
    total = sum(size for _, _, size in FILES)

    def refresh():
        kinds = [b.text() for b in chips if b.isChecked()]
        matches = [
            f for f in FILES if (not kinds or f[1] in kinds) and f[2] >= minimum.value()
        ]
        grid.clearSelection()
        grid.setSortingEnabled(False)
        grid.setRowCount(len(matches))
        for i, file in enumerate(matches):
            for j, value in enumerate(file):
                item = QTableWidgetItem()
                item.setData(Qt.DisplayRole, value)
                if j == 2:
                    item.setData(views.FRACTION_ROLE, value / max(f[2] for f in FILES))
                if j == 0:
                    icon = {
                        "Images": "image",
                        "Data": "layers",
                        "Documents": "file-text",
                        "Audio": "music",
                    }[file[1]]
                    item.setIcon(theme.icon(icon, views.CATEGORY_COLOUR[file[1]]))
                grid.setItem(i, j, item)
        grid.setSortingEnabled(True)
        result.setText(f"{len(matches)} of {len(FILES)} Files")
        share = sum(f[2] for f in matches) / total
        ring.parts = [
            (
                sum(f[2] for f in matches if f[1] == kind) / total,
                views.CATEGORY_COLOUR[kind],
            )
            for kind in KINDS
        ]
        ring.parts.append((1 - share, colours["line"]))
        ring.setText(f"{share:.0%}")
        ring.update()
        status.setText(
            f"{sum(f[2] for f in matches):,} MB in this selection"
            if matches
            else "No matches. Lower the minimum size or clear the filters."
        )

    for index in (1, 2):
        check = QCheckBox(grid.horizontalHeaderItem(index).text(), checked=True)
        check.toggled.connect(lambda shown, i=index: grid.setColumnHidden(i, not shown))
        columns.addWidget(check)
    heights = {"Compact": 26, "Standard": 44, "Large": 58}
    choices(
        density,
        heights,
        lambda key: grid.verticalHeader().setDefaultSectionSize(heights[key]),
    )[1].click()
    summary = note(selection, "Select rows to total their sizes.")

    def selected():
        rows = grid.selectionModel().selectedRows()
        total = sum(grid.item(r.row(), 2).data(Qt.DisplayRole) for r in rows)
        summary.setText(f"{len(rows)} selected  ·  {total:,} MB")

    grid.itemSelectionChanged.connect(selected)
    selection.addWidget(action("Select All", grid.selectAll))
    minimum.valueChanged.connect(refresh)
    refresh()


NAMES = [f[0] for f in FILES]
KINDS = list(dict.fromkeys(f[1] for f in FILES))


def listing(layout, items, name):
    view = QListWidget(accessibleName=name)
    view.addItems(items)
    view.setCurrentRow(0)
    view.setMinimumHeight(124)
    layout.addWidget(view)
    return view


def combo(layout, items, name):
    field = QComboBox(accessibleName=name)
    field.addItems(items)
    layout.addWidget(field)
    return field


def slider(layout, name, value, maximum=100):
    field = QSlider(Qt.Horizontal, accessibleName=name, maximum=maximum, value=value)
    layout.addWidget(field)
    return field


def progress(layout, name, value):
    bar = QProgressBar(textVisible=False, accessibleName=name, value=value)
    layout.addWidget(bar)
    return bar


def search(layout, results, items, placeholder):
    line = row(layout)
    field = QLineEdit(placeholderText=placeholder, accessibleName=placeholder)
    line.addWidget(field)
    clear = action("Clear", field.clear)
    line.addWidget(clear)
    clear.hide()
    view = listing(results, items, placeholder)
    count = note(results, f"{len(items)} results")

    def update(text):
        clear.setVisible(bool(text))
        view.clear()
        view.addItems([item for item in items if text.casefold() in item.casefold()])
        view.setCurrentRow(0)
        count.setText(f"{view.count()} results" if view.count() else "No matches")

    field.textChanged.connect(update)
    view.search_field = field
    return view


def vercel(field, results, toggle, disclosure, preview, recent):
    note(field, "Find a file by name or extension.")
    files = search(field, results, NAMES, "Search Files")
    pin = QPushButton("Pin Preview", checkable=True)
    toggle.addWidget(pin)
    pinned = note(toggle, "Preview follows the selection.")
    show = QPushButton("Show Details", checkable=True, checked=True)
    disclosure.addWidget(show)
    details = note(disclosure, "")

    thumb = QLabel(alignment=Qt.AlignCenter)
    preview.addWidget(thumb)
    caption = note(preview, "")
    history = listing(recent, [], "Recent Files")

    def revisit(item):
        name = item.text()
        files.search_field.clear()
        files.setCurrentItem(files.findItems(name, Qt.MatchExactly)[0])

    history.itemActivated.connect(revisit)

    def update():
        name = files.currentItem().text() if files.currentItem() else ""
        if not pin.isChecked():
            thumb.clear()
            caption.setText(name)
            if name:
                kind = FILES[NAMES.index(name)][1]
                if kind == "Images":
                    thumb.setPixmap(
                        QPixmap(str(ART)).scaledToHeight(140, Qt.SmoothTransformation)
                    )
                else:
                    icon = {
                        "Audio": "music",
                        "Documents": "file-text",
                        "Data": "layers",
                    }[kind]
                    thumb.setPixmap(
                        theme.icon(icon, views.CATEGORY_COLOUR[kind]).pixmap(84, 84)
                    )
                if not history.findItems(name, Qt.MatchExactly):
                    history.insertItem(0, name)
            pin.setEnabled(bool(name))
            details.setText(
                "  ·  ".join(map(str, FILES[NAMES.index(name)])) + " MB"
                if name
                else "No file selected"
            )
        pinned.setText(
            "Preview pinned while you browse."
            if pin.isChecked()
            else "Preview follows the selection."
        )

    files.currentTextChanged.connect(update)
    pin.toggled.connect(update)
    show.toggled.connect(details.setVisible)
    update()


def layui(transfer, tree, paging, rating, order, usage):
    line = row(transfer)
    left = listing(line, NAMES, "Available Files")
    right = listing(line, [], "Selected Files")

    budget = progress(usage, "Transfer Budget", 0)
    remaining = note(usage, "2,048 MB available")

    def reorder(delta):
        i = right.currentRow()
        if i >= 0 and 0 <= i + delta < right.count():
            right.insertItem(i + delta, right.takeItem(i))
            right.setCurrentRow(i + delta)

    for label, delta in (("Move Up", -1), ("Move Down", 1)):
        order.addWidget(action(label, lambda d=delta: reorder(d)))

    def move(source, target):
        if source.currentRow() >= 0:
            target.addItem(source.takeItem(source.currentRow()))
            target.setCurrentRow(target.count() - 1)
            used = sum(
                FILES[NAMES.index(right.item(j).text())][2]
                for j in range(right.count())
            )
            budget.setValue(min(100, round(used / 2048 * 100)))
            remaining.setText(
                f"{abs(2048 - used):,} MB "
                + ("available" if used <= 2048 else "over budget")
            )

    buttons = row(transfer)
    buttons.addWidget(action("Add", lambda: move(left, right)))
    buttons.addWidget(action("Remove", lambda: move(right, left)))
    view = QTreeWidget(headerHidden=True, accessibleName="File Types")
    for kind in KINDS:
        parent = QTreeWidgetItem(view, [kind])
        for name, group, _ in FILES:
            if group == kind:
                QTreeWidgetItem(parent, [name])
    view.topLevelItem(0).setExpanded(True)
    tree.addWidget(view)
    names = note(paging, "\n".join(NAMES[:2]))
    choices(
        paging,
        "1234",
        lambda n: names.setText("\n".join(NAMES[int(n) * 2 - 2 : int(n) * 2])),
    )
    score = metric(rating, "★★★☆☆")
    stars = choices(
        rating, "12345", lambda n: score.setText("★" * int(n) + "☆" * (5 - int(n)))
    )
    stars[2].click()
    note(rating, "Rate the selected take out of five.")


def fluent(toolbar, message, breadcrumb, info, tabs, restore):
    pages = QTabWidget(tabsClosable=True, movable=True, accessibleName="Open Previews")
    tabs.addWidget(pages)
    closed = listing(restore, [], "Closed Tabs")

    def add_tab(i):
        name, kind, size = FILES[i]
        pages.addTab(
            QLabel(f"{kind}   ·   {size:,} MB", alignment=Qt.AlignCenter), name
        )

    for i in (0, 2, 4):
        add_tab(i)

    def close_tab(i):
        closed.insertItem(0, pages.tabText(i))
        closed.setCurrentRow(0)
        pages.widget(i).deleteLater()
        pages.removeTab(i)

    def reopen():
        if closed.currentRow() >= 0:
            add_tab(NAMES.index(closed.takeItem(closed.currentRow()).text()))
            pages.setCurrentIndex(pages.count() - 1)

    pages.tabCloseRequested.connect(close_tab)
    restore.addWidget(action("Reopen Tab", reopen))
    state = note(toolbar, "Preview tools are hidden.")
    buttons = choices(
        toolbar,
        ["Outline", "Inspector", "Filmstrip"],
        lambda _: state.setText(
            "Visible tools  ·  "
            + (", ".join(b.text() for b in buttons if b.isChecked()) or "None")
        ),
        multiple=True,
    )
    warning = note(message, "The network drive is offline. Showing a cached preview.")
    message.addWidget(
        action("Retry", lambda: warning.setText("Connected  ·  Preview refreshed"))
    )
    message.addWidget(action("Dismiss", warning.hide))
    path = ["Home", "Fieldwork", "Audio"]
    folder = note(breadcrumb, "")
    choices(
        breadcrumb,
        path,
        lambda n: folder.setText("  /  ".join(path[: path.index(n) + 1])),
    )[-1].click()
    more = QPushButton("About Offline Files", checkable=True)
    info.addWidget(more)
    detail = note(
        info,
        "Cached previews stay available while the original volume is disconnected.",
    )
    more.toggled.connect(detail.setVisible)
    detail.hide()


def headless(combobox, radio, disclosure, switch, details):
    find = combo(combobox, NAMES, "Choose File")
    find.setEditable(True)
    find.setInsertPolicy(QComboBox.NoInsert)
    find.completer().setFilterMode(Qt.MatchContains)
    note(combobox, "Type part of a filename to complete it.")
    pop = QPushButton("File Actions")
    menu = QMenu(pop)
    pop.setMenu(menu)
    details.addWidget(pop)
    path = note(details, "")

    def file_actions(text):
        pop.setEnabled(text in NAMES)
        path.setText(
            f"Fieldwork / {text}" if text in NAMES else "Choose a matching file"
        )

    menu.addAction(
        "Copy Filename", lambda: QApplication.clipboard().setText(find.currentText())
    )
    menu.addAction(
        "Copy Sample Path", lambda: QApplication.clipboard().setText(path.text())
    )
    find.currentTextChanged.connect(file_actions)
    file_actions(find.currentText())
    for i, title in enumerate(["Fit Page", "Actual Size", "Fit Width"]):
        radio.addWidget(QRadioButton(title, checked=i == 0))
    for k in KINDS:
        toggle = QPushButton(k, checkable=True)
        disclosure.addWidget(toggle)
        detail = note(
            disclosure, "   ·   ".join(n for n, kind, _ in FILES if kind == k)
        )
        toggle.toggled.connect(detail.setVisible)
        detail.setVisible(k == KINDS[0])
        toggle.setChecked(k == KINDS[0])
    follow = QPushButton("Follow Selection", checkable=True)
    switch.addWidget(follow)
    state = note(switch, "Off  ·  Keep the current file open.")
    follow.toggled.connect(
        lambda on: state.setText(
            "On  ·  Open each selected file."
            if on
            else "Off  ·  Keep the current file open."
        )
    )


def shadcn(command, keys, tags, empty, shortcut, conflict):
    commands = {
        "Open Preview": "Space",
        "Toggle Inspector": "I",
        "Zoom In": "Ctrl +",
        "Zoom Out": "Ctrl −",
        "Close Preview": "Esc",
    }
    recorder = QKeySequenceEdit(accessibleName="Shortcut Recorder")
    shortcut.addWidget(recorder)
    message = note(conflict, "Record a shortcut to check for conflicts.")

    def check(seq):
        text = seq.toString()
        used = next(
            (
                name
                for name, binding in commands.items()
                if binding.replace(" ", "+").replace("−", "-") == text
            ),
            None,
        )
        message.setText(
            "Used by " + used
            if used
            else ("Available in this sample" if text else "No shortcut")
        )

    recorder.keySequenceChanged.connect(check)
    shortcut.addWidget(action("Clear Shortcut", recorder.clear))
    view = search(command, command, list(commands), "Find Command")
    key = metric(keys, "Space")
    label = note(keys, "Open Preview")
    view.currentTextChanged.connect(
        lambda t: (key.setText(commands.get(t, "—")), label.setText(t))
    )
    tokens = choices(
        tags, ["Raw", "Edited", "Favourite"], lambda _: update(), multiple=True
    )
    count = note(tags, "No tags selected")

    def update():
        count.setText(
            "  ·  ".join(b.text() for b in tokens if b.isChecked())
            or "No tags selected"
        )

    title = metric(empty, "No Favourites")
    note(empty, "Try adding or removing a sample file.")
    toggle = QPushButton("Favourite", checkable=True)
    empty.addWidget(toggle)
    toggle.toggled.connect(
        lambda active: title.setText(NAMES[0] if active else "No Favourites")
    )


def mantine(pills, dates, time, range_input, matches, presets):
    field = QLineEdit(
        placeholderText="Add a tag and press Enter",
        accessibleName="New Tag",
        maxLength=18,
    )
    pills.addWidget(field)
    tags = listing(pills, ["Fieldwork", "Review"], "Tags")

    def add():
        tag = field.text().strip()
        if tag and not tags.findItems(tag, Qt.MatchFixedString):
            tags.addItem(tag)
        field.clear()

    field.returnPressed.connect(add)
    pills.addWidget(action("Remove Tag", lambda: tags.takeItem(tags.currentRow())))
    date = QDateEdit(
        QDate(2026, 12, 19), calendarPopup=True, accessibleName="Modified Since"
    )
    dates.addWidget(date)
    clock = QTimeEdit(QTime(9, 30), accessibleName="Modified After")
    time.addWidget(clock)
    summary = note(time, "")

    def update():
        summary.setText("Modified after " + date.text() + " at " + clock.text())

    date.dateChanged.connect(update)
    clock.timeChanged.connect(update)
    update()
    interval = metric(range_input, "")
    low = slider(range_input, "From", 20)
    high = slider(range_input, "To", 80)

    def change():
        low.setMaximum(high.value())
        high.setMinimum(low.value())
        interval.setText(f"{low.value()} – {high.value()} s")

        rows.clear()
        for name, secs in recordings:
            if low.value() <= secs <= high.value():
                rows.addItem(f"{name}   ·   {secs} s")
        count.setText(f"{rows.count()} of {len(recordings)} recordings")

    recordings = [
        ("Afterglow", 32),
        ("Dawn", 2),
        ("Ridge", 54),
        ("Low Tide", 78),
        ("Orbit", 92),
    ]
    rows = listing(matches, [], "Matching Recordings")
    count = note(matches, "")
    days = {"Today": 0, "Week": 7, "Month": 30}
    choices(
        presets,
        days,
        lambda label: date.setDate(QDate.currentDate().addDays(-days[label])),
    )[0].click()
    low.valueChanged.connect(change)
    high.valueChanged.connect(change)
    change()


def hero(otp, area, meter, group, card, validation):
    pin = QLineEdit(
        placeholderText="000000", accessibleName="Sample Code", inputMask="999999"
    )
    otp.addWidget(pin)
    check = note(otp, "Try a six-digit sample code.")
    pin.textChanged.connect(
        lambda t: check.setText("Complete" if len(t) == 6 else f"{len(t)} of 6 digits")
    )
    caption = QLineEdit("Field recording", maxLength=64, accessibleName="Caption")
    area.addWidget(caption)
    count = note(area, f"{len(caption.text())} / 64")
    caption.textChanged.connect(lambda t: count.setText(f"{len(t)} / 64"))
    percent = metric(meter, "64%")
    bar = progress(meter, "Storage", 64)
    amount = slider(meter, "Storage Used", 64)
    amount.valueChanged.connect(bar.setValue)
    amount.valueChanged.connect(lambda v: percent.setText(f"{v}%"))
    filename = QLineEdit("Twilight.svg", accessibleName="Export Filename")
    validation.addWidget(filename)
    feedback = note(validation, "")
    sample = QLabel(wordWrap=True)
    sample.setTextFormat(Qt.PlainText)
    card.addWidget(sample)
    summary = note(group, "Select the metadata to display.")
    checks = [QCheckBox(title) for title in ("File Size", "Dimensions", "Created")]

    def preview():
        name = filename.text().strip()
        valid = bool(name and "/" not in name and name not in (".", ".."))
        feedback.setText(
            "Valid filename" if valid else "Enter a filename without a path"
        )
        lines = [caption.text(), name if valid else "—"]
        lines.extend(
            f"{b.text()}    {v}"
            for b, v in zip(checks, ("810 MB", "800 × 600", "19 Dec 2026"))
            if b.isChecked()
        )
        sample.setText("\n".join(lines))

    filename.textChanged.connect(preview)
    caption.textChanged.connect(preview)
    for box in checks:
        group.addWidget(box)
        box.toggled.connect(preview)
        box.toggled.connect(
            lambda: summary.setText(
                f"{sum(b.isChecked() for b in checks)} fields visible"
            )
        )

    checks[0].setChecked(True)


def mudblazor(stepper, chips, expansion, snackbar, queue, detail):
    title = metric(stepper, "")
    bar = progress(stepper, "Review Progress", 0)
    line = row(stepper)
    steps = ["Select", "Review", "Export"]
    back = action("Back", lambda: step(-1))
    forward = action("Next", lambda: step(1))
    line.addWidget(back)
    line.addWidget(forward)
    index = 0

    def step(delta):
        nonlocal index
        index += delta
        title.setText(f"{index + 1}   {steps[index]}")
        bar.setValue(round((index + 1) / 3 * 100))
        back.setEnabled(index > 0)
        forward.setEnabled(index < 2)

    step(0)
    files = note(chips, "")
    choices(
        chips,
        KINDS,
        lambda k: files.setText("   ·   ".join(n for n, kind, _ in FILES if kind == k)),
    )[0].click()
    for title_text, info in [
        ("Format", "FLAC   ·   24 bit   ·   Stereo"),
        ("Source", "Fieldwork / Audio / Obsidian.flac"),
    ]:
        toggle = QPushButton(title_text, checkable=True)
        expansion.addWidget(toggle)
        label = note(expansion, info)
        toggle.toggled.connect(label.setVisible)
        toggle.setChecked(title_text == "Format")
        label.setVisible(toggle.isChecked())
    tracks = listing(queue, NAMES[:2], "Review Queue")
    current = metric(detail, "")
    properties = note(detail, "")

    def describe(name):
        if name:
            current.setText(name)
            properties.setText(
                f"{FILES[NAMES.index(name)][2]:,} MB   ·   {name.split('.')[-1].upper()}"
            )

    tracks.currentTextChanged.connect(describe)
    describe(tracks.currentItem().text())
    status = note(snackbar, "Obsidian.flac is ready to review.")
    line = row(snackbar)
    remove = action("Remove", lambda: change(True))
    undo = action("Undo", lambda: change(False))
    line.addWidget(remove)
    line.addWidget(undo)
    undo.hide()

    saved = []

    def change(removed):
        if removed:
            index = tracks.currentRow()
            saved.append((index, tracks.takeItem(index)))
        else:
            index, item = saved.pop()
            tracks.insertItem(index, item)
            tracks.setCurrentRow(index)
        remove.setVisible(not removed)
        undo.setVisible(removed)
        status.setText(
            "Removed from the queue." if removed else "Restored to the queue."
        )


def radix_themes(avatar, badges, segmented, data, palette):
    line = row(avatar)
    pict = QLabel()
    line.addWidget(pict)
    name = QLabel()
    line.addWidget(name, 1)
    note(avatar, "Choose a preview profile below.")
    status = row(badges)
    for word, color in (
        ("Local", "#77d4bf"),
        ("Pinned", "#feb802"),
        ("Read Only", "#9bafff"),
    ):
        badge = QLabel(word, alignment=Qt.AlignCenter)
        badge.setStyleSheet(
            f"background:{color}; color:#182027; border-radius:10px; padding:5px; font-weight:600"
        )
        status.addWidget(badge)
    note(badges, "Location, pin state and permissions")
    sample = QLabel("Active Profile", alignment=Qt.AlignCenter)
    palette.addWidget(sample)
    tones = {"Amber": "#ffbc37", "Sage": "#70c8a6", "Iris": "#a49aff"}

    def tint(tone):
        sample.setStyleSheet(
            f"color:#191919; background:{tones[tone]}; border-radius:6px; padding:10px"
        )
        name.setStyleSheet(f"border-left:3px solid {tones[tone]}; padding-left:10px")

    choices(palette, tones, tint)[0].click()
    rows = []
    for title in ("Filename", "Type", "Size"):
        line = row(data)
        line.addWidget(QLabel(title, objectName="muted"), 1)
        label = QLabel()
        line.addWidget(label)
        rows.append(label)

    def profile(kind):
        pict.setPixmap(
            QPixmap(
                str(
                    theme.ARTWORK
                    / "peek"
                    / (
                        {
                            "Audio": "media",
                            "Images": "images",
                            "Documents": "documents",
                        }[kind]
                        + ".png"
                    )
                )
            ).scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
        name.setText(kind + " Preview")
        file = next(f for f in FILES if f[1] == kind)
        for label, text in zip(rows, (*file[:2], f"{file[2]:,} MB")):
            label.setText(text)

    choices(segmented, KINDS[:3], profile)[0].click()


def radix_primitives(accordion, tabs, popover, alert, aspect, menu_card):
    image = QPixmap(str(ART))
    sections = []

    def expand():
        for btn, label in sections:
            label.setVisible(btn.isChecked())

    group = QButtonGroup(accordion.parentWidget())
    for key, title in (
        ("Location", "Fieldwork / Images"),
        ("Dimensions", f"{image.width()} × {image.height()} px"),
        ("Colour", "RGB   ·   sRGB"),
    ):
        btn = QPushButton(key, checkable=True)
        group.addButton(btn)
        accordion.addWidget(btn)
        sections.append((btn, note(accordion, title)))
        btn.clicked.connect(expand)
    sections[0][0].click()
    crop = combo(aspect, ["Original", "Square", "16 ∶ 9"], "Crop Ratio")
    info = note(aspect, "")
    canvas = views.ImageCanvas(image)
    canvas.setMinimumHeight(175)
    tabs.addWidget(canvas, 1)
    pages = QTabWidget(accessibleName="Metadata")
    pages.setMaximumHeight(112)
    for text, caption in (
        ("Details", "Twilight.svg   ·   810 MB"),
        ("History", "Imported at 09:14\nTagged at 09:16"),
        ("Notes", "Blue-hour exposure"),
    ):
        pages.addTab(QLabel(caption, alignment=Qt.AlignCenter), text)
    tabs.addWidget(pages)
    open_menu = QPushButton("Image Options")
    menu = QMenu(open_menu)
    result = note(alert, "Original   ·   0°")
    angle = 0

    def rotate(delta):
        nonlocal angle
        angle = (angle + delta) % 360 if delta else 0
        source = image
        if crop.currentIndex() == 1:
            source = image.copy(100, 0, 600, 600)
        if crop.currentIndex() == 2:
            source = image.copy(0, 75, 800, 450)
        source = source.transformed(QTransform().rotate(angle))
        canvas.setPixmap(source)
        info.setText(f"{source.width()} × {source.height()} px")
        result.setText(
            f"Unsaved rotation   ·   {angle}°" if angle else "Original   ·   0°"
        )
        discard.setEnabled(bool(angle or crop.currentIndex()))

    crop.currentIndexChanged.connect(lambda: rotate(360))
    note(menu_card, "Right-click the image to rotate or reset it.")
    canvas.setContextMenuPolicy(Qt.CustomContextMenu)
    canvas.customContextMenuRequested.connect(
        lambda pt: menu.popup(canvas.mapToGlobal(pt))
    )

    for title, delta in (
        ("Rotate Left", -90),
        ("Rotate Right", 90),
        ("Flip 180°", 180),
    ):
        menu.addAction(title, lambda checked=False, delta=delta: rotate(delta))
    menu.addAction("Reset Image", lambda: (crop.setCurrentIndex(0), rotate(0)))
    open_menu.setMenu(menu)
    popover.addWidget(open_menu)

    def confirm():
        dialog = QMessageBox(
            QMessageBox.Question,
            "Discard Changes",
            "Discard the sample rotation?",
            QMessageBox.Discard | QMessageBox.Cancel,
            alert.parentWidget(),
        )
        dialog.setDefaultButton(QMessageBox.Cancel)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.finished.connect(
            lambda answer: (
                (crop.setCurrentIndex(0), rotate(0))
                if answer == QMessageBox.Discard
                else None
            )
        )
        dialog.open()

    discard = action("Discard Changes", confirm)
    alert.addWidget(discard)
    rotate(90)


def carousel(layout, names):
    art = QLabel(alignment=Qt.AlignCenter)
    layout.addWidget(art)
    caption = note(layout, "")
    line = row(layout)
    index = 0

    def move(delta):
        nonlocal index
        index = (index + delta) % len(names)
        name = names[index]
        art.setPixmap(
            QPixmap(str(theme.ARTWORK / "peek" / (name + ".png"))).scaled(
                96, 96, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        )
        caption.setText(f"{index + 1} / {len(names)}    ·    {name.title()}")

    line.addWidget(action("Previous", lambda: move(-1)))
    line.addWidget(action("Next", lambda: move(1)))
    move(0)


def vant(quantity, picker, sheet, notice, summary, package):
    copies = metric(quantity, "1 Copy")
    line = row(quantity)
    field = QSpinBox(minimum=1, maximum=12, accessibleName="Copies")
    line.addWidget(action("−", field.stepDown))
    line.addWidget(field)
    line.addWidget(action("+", field.stepUp))
    field.valueChanged.connect(
        lambda v: copies.setText(f"{v} Copies" if v > 1 else "1 Copy")
    )
    destination = listing(
        picker, ["Downloads", "Pictures", "Archive", "Shared"], "Destination"
    )
    fmt = combo(package, ["ZIP", "TAR", "7z"], "Archive Format")
    amount = metric(summary, "")
    description = note(summary, "")

    def total():
        amount.setText(f"{field.value() * 108:,} kB")
        description.setText(
            f"{field.value()} × Fieldwork.{fmt.currentText().lower()}  →  {destination.currentItem().text()}"
        )

    field.valueChanged.connect(total)
    destination.currentTextChanged.connect(total)
    fmt.currentIndexChanged.connect(total)
    total()
    target = note(picker, "Downloads")
    destination.currentTextChanged.connect(target.setText)
    show = QPushButton("Share", checkable=True)
    sheet.addWidget(show)
    message = note(sheet, "Choose a sample destination.")

    def share(name):
        message.setText(f"{description.text()}   ·   {name}   ·   Simulation")
        show.setChecked(False)

    for name in ["Nearby Device", "Mailbox", "Link"]:
        option = action(name, lambda name=name: share(name))
        sheet.addWidget(option)
        show.toggled.connect(option.setVisible)
        option.hide()
    banner = note(notice, "Large file   ·   Use Wi-Fi to send this archive.")
    close = QPushButton("Hide Notice", checkable=True)
    notice.addWidget(close)
    close.toggled.connect(banner.setHidden)
    close.toggled.connect(
        lambda hide: close.setText("Show Notice" if hide else "Hide Notice")
    )


def daisy(carousel_card, swap, stat, joined, compare):
    source = QPixmap(str(ART))
    canvas = views.ImageCanvas(source)
    canvas.setMinimumHeight(160)
    compare.addWidget(canvas)
    split = slider(compare, "Compare Exposure", 50)

    def render(position):
        pix = source.copy()
        x = round(pix.width() * position / 100)
        with QPainter(pix) as painter:
            painter.fillRect(
                x, 0, pix.width() - x, pix.height(), QColor(10, 18, 62, 128)
            )
            painter.fillRect(x, 0, 3, pix.height(), Qt.white)
        canvas.setPixmap(pix)

    split.valueChanged.connect(render)
    render(50)
    carousel(carousel_card, ["images", "folders", "media", "data"])
    icon = QLabel(alignment=Qt.AlignCenter)
    swap.addWidget(icon)
    toggle = QPushButton("Swap", checkable=True)
    swap.addWidget(toggle)

    def change(playing):
        icon.setPixmap(
            theme.icon("pause" if playing else "play", theme.AMBER).pixmap(48, 48)
        )
        icon.setAccessibleName("Pause" if playing else "Play")

    toggle.toggled.connect(change)
    change(False)
    note(stat, "Combined size")
    amount = metric(stat, "")
    percent = note(stat, "")

    def stats(kind):
        total = sum(size for _, k, size in FILES if k == kind)
        amount.setText(f"{total:,} MB")
        percent.setText(f"{total / 4096:.1%} of Fieldwork")

    buttons = choices(joined, KINDS, stats)
    joined.itemAt(0).layout().setSpacing(0)
    buttons[0].click()


def ant(cascader, timeline, tree, result, queue):
    kind = combo(cascader, KINDS, "File Type")
    files = combo(cascader, [], "File")

    def refresh():
        files.clear()
        files.addItems([name for name, k, _ in FILES if k == kind.currentText()])

    kind.currentTextChanged.connect(refresh)
    refresh()
    log = listing(
        timeline,
        [
            "09:12    •    Folder opened",
            "09:14    •    Files indexed",
            "09:17    •    Ready for review",
        ],
        "History",
    )
    detail = note(timeline, "Fieldwork")
    log.currentRowChanged.connect(
        lambda i: detail.setText(
            ["Fieldwork", "8 files   ·   4 types", "No warnings"][i]
        )
    )
    view = QTreeWidget(headerHidden=True, accessibleName="Selected Types")
    tree.addWidget(view)
    root = QTreeWidgetItem(view, ["All Types"])
    root.setFlags(root.flags() | Qt.ItemIsAutoTristate | Qt.ItemIsUserCheckable)
    for k in KINDS:
        child = QTreeWidgetItem(root, [k])
        child.setCheckState(0, Qt.Checked)
    root.setExpanded(True)
    count = note(tree, "4 types")
    view.itemChanged.connect(
        lambda: count.setText(
            f"{sum(root.child(i).checkState(0) == Qt.Checked for i in range(4))} types"
        )
    )
    title = metric(result, "Ready")
    message = note(result, "Run the sample import.")

    batch = listing(queue, [], "Imported Files")
    queue.addWidget(action("Clear Batch", batch.clear))

    def run():
        if not batch.findItems(files.currentText(), Qt.MatchExactly):
            batch.addItem(files.currentText())
        title.setText("Imported")
        message.setText(files.currentText() + "   ·   Simulation only")

    result.addWidget(action("Import", run))


def huskar(watermark, preview, color, collapse, size, rotation, comparison):
    from qv.app.settings_samples import sample_image

    images = {
        "Twilight": QPixmap(str(ART)),
        "Sunrise": QPixmap.fromImage(sample_image()),
    }
    marked = views.ImageCanvas(images["Twilight"])
    marked.setObjectName("watermarkPreview")
    marked.setMinimumHeight(210)
    watermark.addWidget(marked, 1)
    text = QLineEdit("FIELDWORK", maxLength=18, accessibleName="Watermark")
    watermark.addWidget(text)
    photo = combo(preview, images.keys(), "Artwork")
    details = note(preview, "")
    opacity = slider(preview, "Watermark Opacity", 85)
    swatch = metric(color, "")
    colors = {
        "Amber": "#feb802",
        "Mint": "#73d7bc",
        "Iris": "#919aff",
        "Rose": "#eb8999",
    }
    toggle = QPushButton("Placement", checkable=True, checked=True)
    collapse.addWidget(toggle)
    corner = combo(
        collapse,
        ["Bottom Right", "Bottom Left", "Top Right", "Top Left"],
        "Watermark Position",
    )
    toggle.toggled.connect(corner.setVisible)

    scale = slider(size, "Stamp Size", 34, 64)
    scale.setMinimum(12)
    angle = slider(rotation, "Stamp Angle", 0, 90)
    angle.setMinimum(-90)
    readout = note(rotation, "")
    original = QPushButton("Original", checkable=True)
    comparison.addWidget(original)

    def stamp():
        readout.setText(f"{angle.value()}°   ·   {scale.value()} px")
        copy = images[photo.currentText()].copy()
        details.setText(
            f"{copy.width()} × {copy.height()}    ·    {opacity.value()}% opacity"
        )
        p = QPainter(copy)
        p.setOpacity(0 if original.isChecked() else opacity.value() / 100)
        p.setPen(QColor(swatch.text()))
        font = p.font()
        font.setPixelSize(scale.value())
        font.setBold(True)
        p.setFont(font)
        position = corner.currentText()
        align = Qt.AlignBottom if position.startswith("Bottom") else Qt.AlignTop
        align |= Qt.AlignLeft if position.endswith("Left") else Qt.AlignRight
        bounds = p.fontMetrics().boundingRect(
            copy.rect().adjusted(28, 28, -28, -28), align, text.text()
        )
        center = bounds.center()
        p.translate(center)
        p.rotate(angle.value())
        p.translate(-center)
        p.drawText(copy.rect().adjusted(28, 28, -28, -28), align, text.text())
        p.end()
        marked.setPixmap(copy)

    def paint(name):
        swatch.setText(colors[name].upper())
        swatch.setStyleSheet(
            f"background:{colors[name]}; color:#182027; padding:14px; border-radius:8px"
        )
        stamp()

    choices(color, colors, paint)[0].click()
    text.textChanged.connect(stamp)
    photo.currentTextChanged.connect(stamp)
    corner.currentTextChanged.connect(stamp)
    angle.valueChanged.connect(stamp)
    scale.valueChanged.connect(stamp)
    original.toggled.connect(stamp)
    opacity.valueChanged.connect(stamp)


LIBRARIES = {
    "Ant Design": (
        "documents",
        ant,
        "Pick a file to simulate an import and inspect the folder history.",
        ("Cascader", "Timeline", "Tree Checkbox", "Result", "Import Batch"),
    ),
    "Blueprint": (
        "data",
        blueprint,
        "Filter and sort a folder inventory.",
        (
            "Data Table",
            "Multi Select",
            "Numeric Input",
            "Callout",
            "Column Chooser",
            "Row Density",
            "Selection Footer",
        ),
    ),
    "BoardUI": (
        "layouts",
        charts,
        "Explore file sizes, folder share and the number of files above each threshold.",
        (
            "Heatmap",
            "Funnel",
            "File Statistics",
            "Stage Bars",
            "Treemap",
            "Progress Circle",
        ),
    ),
    "daisyUI": (
        "media",
        daisy,
        "Browse artwork, swap the playback icon and compare folder totals.",
        ("Carousel", "Swap", "Stat", "Join", "Image Diff"),
    ),
    "Fluent UI": (
        "file-managers",
        fluent,
        "Explore a file browser on a disconnected drive.",
        (
            "Toolbar",
            "Message Bar",
            "Breadcrumb",
            "Info Label",
            "Closable Tabs",
            "Recently Closed",
        ),
    ),
    "Headless UI": (
        "accessibility",
        headless,
        "Try keyboard navigation and file completion.",
        (
            "Combobox",
            "Radio Group",
            "Disclosure Group",
            "Toggle Switch",
            "File Popover",
        ),
    ),
    "HeroUI": (
        "integrations",
        hero,
        "Test field limits and metadata options.",
        (
            "Input OTP",
            "Text Field",
            "Meter",
            "Checkbox Group",
            "Metadata Card",
            "Filename Validation",
        ),
    ),
    "Layui": (
        "folders",
        layui,
        "Organise a selection of field recordings.",
        ("Transfer", "Tree", "Pagination", "Rating", "Sort Queue", "Transfer Budget"),
    ),
    "Magic UI": (
        "engines",
        effects,
        "Replay to trace files into a folder and watch the counter fill.",
        (
            "Animated Beam",
            "Number Ticker",
            "Shine Border",
            "Typing Animation",
            "Ripple",
            "Marquee",
        ),
    ),
    "Mantine": (
        "profiles",
        mantine,
        "Filter media by tags, date, time and duration.",
        (
            "Tags Input",
            "Date Picker",
            "Time Input",
            "Range Slider",
            "Duration Filter",
            "Date Presets",
        ),
    ),
    "MudBlazor": (
        "actions",
        mudblazor,
        "Walk through a media review and undo a removal.",
        (
            "Stepper",
            "Chip Set",
            "Expansion Panels",
            "Snackbar",
            "Review Queue",
            "Track Details",
        ),
    ),
    "PyHuskarUI": (
        "layouts",
        huskar,
        "Edit a watermark and inspect artwork without saving changes.",
        (
            "Watermark",
            "Image Preview",
            "Colour Picker",
            "Collapse",
            "Stamp Size",
            "Stamp Angle",
            "Original Preview",
        ),
    ),
    "Radix Primitives": (
        "general",
        radix_primitives,
        "Inspect image metadata and test a discard confirmation.",
        (
            "Accordion",
            "Tabs",
            "Dropdown Menu",
            "Alert Dialog",
            "Aspect Ratio",
            "Context Menu",
        ),
    ),
    "Radix Themes": (
        "appearance",
        radix_themes,
        "Switch profiles to inspect the corresponding sample file.",
        ("Avatar", "Badges", "Segmented Control", "Data List", "Accent Swatches"),
    ),
    "React Bits": (
        "renderers",
        effects,
        "Replay to compare text reveals, a growing file list and a waveform.",
        (
            "Split Text",
            "Decrypted Text",
            "Animated List",
            "Waves",
            "Blur Text",
            "Pixel Reveal",
            "Spotlight",
        ),
    ),
    "Recharts": (
        "data",
        charts,
        "Inspect sample file sizes with the pointer or arrow keys. The line shows the running mean.",
        (
            "Composed Chart",
            "Radar Chart",
            "Scatter Plot",
            "Radial Bar",
            "Pie Chart",
            "Waterfall",
        ),
    ),
    "shadcn/ui": (
        "shortcuts",
        shadcn,
        "Find a keyboard shortcut and try tagging a favourite.",
        (
            "Command",
            "Keyboard Shortcut",
            "Toggle Group",
            "Empty State",
            "Shortcut Recorder",
            "Conflict Check",
        ),
    ),
    "Tremor": (
        "performance",
        charts,
        "Compare files by size. Hover or use the arrow keys to read each value.",
        (
            "Bar List",
            "Category Bar",
            "Tracker",
            "Spark Area",
            "Delta Badge",
            "Bullet Chart",
        ),
    ),
    "Vant": (
        "images",
        vant,
        "Try touch-friendly controls for sharing an archive.",
        (
            "Quantity Input",
            "Picker",
            "Action Sheet",
            "Notice Bar",
            "Transfer Summary",
            "Package Picker",
        ),
    ),
    "Vercel UI": (
        "focus",
        vercel,
        "Search the sample folder and pin one file while browsing.",
        (
            "Search Field",
            "Listbox",
            "Toggle Button",
            "Disclosure",
            "File Preview",
            "Recent Files",
        ),
    ),
}


class Gallery(QScrollArea):
    def __init__(self, lab, name):
        super().__init__()
        self.setWidgetResizable(True)
        body = QWidget(objectName="catalogue")
        self.setWidget(body)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(lab.settings["Spacing"] + 6)
        c = lab.colours
        panel = QColor(lab.panel)
        panel.setAlphaF(lab.settings["Surface opacity"] / 100)
        self.setStyleSheet(
            Template(theme.STEPPERS).substitute(c)
            + f"""
            QWidget#catalogue {{ background: {lab.bg}; }}
            QFrame#example {{ background: {panel.name(QColor.HexArgb)}; border: 1px solid {lab.line}; border-radius: {lab.settings["Radius"]}px; }}
            QLabel#caption {{ font-weight: 600; font-size: {lab.settings["Text size"] + 2}px; }}
            QLabel#metric {{ font-size: {lab.settings["Text size"] + 12}px; font-weight: 600; color: {theme.readable(lab.accent, c)}; }}
            QTableWidget, QTreeWidget, QListWidget, QSpinBox, QDateEdit, QTimeEdit {{
                background: {lab.bg}; alternate-background-color: {c["surface"]}; border: 1px solid {lab.line};
                selection-background-color: {lab.accent}; selection-color: {lab.ink}; padding: 4px; border-radius: 6px;
            }}
            QProgressBar {{ background: {lab.bg}; border: none; border-radius: 5px; min-height: 10px; max-height: 10px; }}
            QProgressBar::chunk {{ background: {lab.accent}; border-radius: 5px; }}
            QTabWidget::pane, QMenu {{ background: {lab.bg}; border: 1px solid {lab.line}; }}
            QTabBar::tab, QMenu::item {{ background: {c["btn"]}; padding: 6px 12px; }}
            QTabBar::tab:selected, QMenu::item:selected {{ background: {lab.accent}; color: {lab.ink}; }}
            QHeaderView::section {{ background: {c["surface"]}; padding: 6px; border: none; }}
        """
        )
        _, build, _, titles = LIBRARIES[name]
        self.primary = {
            blueprint: 0,
            huskar: 0,
            radix_primitives: 1,
            vercel: 1,
            layui: 0,
            shadcn: 0,
        }.get(build)
        self.highlight = theme.readable(lab.accent, c)
        self.cards = []
        layouts = []
        for i, title in enumerate(titles):
            card = QFrame(objectName="example", accessibleName=title)
            self.cards.append(card)
            column = QVBoxLayout(card)
            column.setContentsMargins(22, 20, 22, 20)
            heading = row(column)
            icon = QLabel()
            icon.setPixmap(
                theme.icon(
                    (
                        "layers",
                        "mouse-pointer-click",
                        "settings-2",
                        "activity",
                        "eye",
                        "palette",
                        "image",
                    )[i % 7],
                    theme.readable(lab.accent, c),
                ).pixmap(18, 18)
            )
            heading.addWidget(icon)
            heading.addWidget(QLabel(title, objectName="caption"), 1)
            if i != self.primary:
                column.addStretch()
            demo = QVBoxLayout()
            demo.setSpacing(lab.settings["Spacing"] + 4)
            column.addLayout(demo)
            layouts.append(demo)
            if i != self.primary:
                column.addStretch()
        content = QVBoxLayout(body)
        content.setContentsMargins(0, 0, 0, 0)
        if build is charts:
            charts(lab, titles, layouts, content)
        elif build is effects:
            effects(lab, titles, layouts)
        elif build is blueprint:
            build(*layouts, colours=c)
        else:
            build(*layouts)
        content.addLayout(self.grid, 1)
        self.columns = 0
        self.arrange(2)

    def reveal(self, index):
        for i, card in enumerate(self.cards):
            card.setStyleSheet(
                "QFrame#example { border-color: " + self.highlight + "; }"
                if i == index
                else ""
            )
        QTimer.singleShot(0, self, lambda: self.ensureWidgetVisible(self.cards[index]))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        columns = 2 if self.viewport().width() >= 830 else 1
        self.arrange(columns)

    def arrange(self, columns):
        if columns == self.columns:
            return
        self.columns = columns
        split = columns == 2 and self.primary is not None
        self.grid.setColumnStretch(0, 3 if split else 0)
        self.grid.setColumnStretch(1, 2 if split else 0)
        span = min(3, len(self.cards) - 1)
        for i, card in enumerate(self.cards):
            if split and i > span:
                n = i - span - 1
                self.grid.addWidget(
                    card,
                    span + n // 2,
                    n % 2,
                    1,
                    2 if i == len(self.cards) - 1 and n % 2 == 0 else 1,
                )
            elif not split:
                self.grid.addWidget(card, i // columns, i % columns)
            elif i == self.primary:
                self.grid.addWidget(card, 0, 0, span, 1)
            else:
                self.grid.addWidget(card, i - int(i > self.primary), 1)
