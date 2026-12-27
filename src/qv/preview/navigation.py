"""Navigation, search and hover previews for the active view."""

import json
import os
import stat
from string import Template

from PySide6.QtCore import (
    QEvent,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    QRect,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeySequence,
    QPainter,
    QPixmap,
    QShortcut,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTextEdit,
    QTreeWidget,
    QVBoxLayout,
    QWidget,
)

from qv.desktop import keycaps
from qv.preview import gauges, action_ui, views


class BrowsePopup(QScrollArea):
    def __init__(self, shell, filters, key):
        super().__init__(shell)
        self.setWindowFlags(Qt.Popup)
        self.setObjectName("browsePopup")
        self.setAccessibleName("Browse")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        views.set_theme_style(self, Template(keycaps.STYLE + """
            #browsePopup { background: $popover; border: 1px solid $popover_border; border-radius: 8px; }
            #browsePopup > QWidget > QWidget { background: $popover; }
            #browseTitle { color: $text_bright; font-size: 12.5px; font-weight: 600; padding: 0 0 4px; }
        """), shell.theme)
        self.setWidget(filters)
        filters.layout().setContentsMargins(12, 10, 12, 12)
        header = QHBoxLayout()
        self.title = QLabel("Browse", objectName="browseTitle")
        header.addWidget(self.title, 1)
        keycaps.add_keys(header, QKeySequence(key))
        filters.layout().addLayout(header, 0, 0, 1, 2)
        filters.changed.connect(self.sync)
        self.button = shell.bar.add_button("", "Browse", checkable=True, first=True)
        self.button.setIcon(views.control_icon("search", shell.theme["text"]))
        self.button.clicked.connect(self.toggle)
        self.shortcut = QShortcut(QKeySequence(key), shell, activated=self.toggle)
        self.close_key = QShortcut(QKeySequence(key), self, activated=self.hide)
        self.hint = f"Browse ({key})" if key else "Browse"
        self.button.setToolTip(self.hint)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.hide)
        filters.name.returnPressed.connect(self.hide)

    def toggle(self):
        if self.isVisible():
            self.hide()
            return
        shell = self.parentWidget()
        area = shell.rect().adjusted(6, 0, -6, -6)
        top = shell.bar.geometry().bottom() + 5
        hint = self.widget().sizeHint()
        self.resize(min(area.width(), max(260, hint.width() + 20)),
                    min(area.bottom() - top, hint.height() + 2))
        right = self.button.mapTo(shell, self.button.rect().bottomRight()).x()
        self.move(shell.mapToGlobal(QPoint(max(area.left(), right - self.width()), top)))
        self.button.setChecked(True)
        self.show()
        self.widget().name.setFocus()

    def sync(self):
        filters = self.widget()
        count = len(filters.types) + len(filters.ages) + len(filters.suffixes) + bool(filters.name.text())
        summary = views.plural(count, "Filter") if count else ""
        self.title.setText(f"Browse · {summary}" if count else "Browse")
        self.button.setChecked(self.isVisible() or bool(count))
        self.button.setAccessibleDescription(summary)
        self.button.setToolTip(f"{self.hint} · {summary}" if count else self.hint)

    def hideEvent(self, event):
        self.sync()
        super().hideEvent(event)


class FileFilters(QWidget):
    """Browse by filename and any combination of the available file types."""

    changed = Signal()

    def __init__(self, window, kinds, apply):
        super().__init__(window._shell.inspector)
        self.types = set()
        self.chips = {}
        self.age_chips = {}
        self.ages = set()
        self.suffix_chips = {}
        self.suffixes = set()
        self.ranges = {}  # "Size" or "Date" -> (low, high)
        self.range_labels = {}
        self.name = QLineEdit(placeholderText="Filter by Name", objectName="filterName")
        self.name.setAccessibleName("Filter by Name")
        self.name.setClearButtonEnabled(True)
        self.name.focusInEvent = window._wrap_focus(self.name.focusInEvent, False)
        self.name.focusOutEvent = window._wrap_focus(self.name.focusOutEvent, True)
        from qv.desktop import theme as palette_theme

        views.set_theme_style(self, Template(palette_theme.checkbox_style(window.theme) + """
            #filterName { background: $surface_alt; color: $text; border: 1px solid $input_border;
                border-radius: $radius_btn; padding: 4px 9px; min-height: 22px; font-size: 12px; }
            #filterName:focus { border-color: $ring; }
            QCheckBox { spacing: 8px; color: $text; font-size: 12px; padding: 3px 2px; }
            #typeChip { background: transparent; color: $text_soft; border: 1px solid $line;
                border-radius: $radius_btn; min-height: 24px; padding: 3px 9px; font-size: 12px; text-align: left; }
            #typeChip:hover, #typeChip:checked { background: $tint; border-color: $tint_line; color: $text_bright; }
            #typeChip:focus { border-color: $ring; }
            #typeChip[variant="ghost"] { border-color: transparent; color: $muted_fg; }
            #typeChip[variant="ghost"]:enabled:hover { background: $surface; border-color: $line; color: $text_bright; }
            #typeChip:disabled { color: $text_muted; }
        """), window.theme)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        grid.addWidget(self.name, 1, 0, 1, 2)
        self.deep = QCheckBox("Include Subfolders")
        self.deep.setVisible(False)
        self.deep.clicked.connect(self.refresh)
        grid.addWidget(self.deep, 2, 0, 1, 2)
        self.clear = action_ui.FramedButton("Clear", objectName="typeChip", variant="ghost")
        self.clear.setAccessibleName("Clear")
        self.clear.setEnabled(False)
        self.clear.clicked.connect(self.reset)
        self.add_types(kinds)
        self.apply = apply
        self.name.textChanged.connect(self.refresh)

    def set_range(self, key, picked, label=""):
        if picked is None:
            self.ranges.pop(key, None)
        else:
            self.ranges[key], self.range_labels[key] = picked, label
        self.refresh()

    def active(self):
        """(label, undo) for each filter in force."""
        rows = []
        if self.name.text():
            rows.append((f"Name: {self.name.text()}", self.name.clear))
        for chips in (self.chips, self.age_chips, self.suffix_chips):
            rows += [(label, chip.click) for label, chip in chips.items() if chip.isChecked()]
        rows += [(f"{key}: {self.range_labels[key]}", lambda k=key: self.set_range(k, None)) for key in self.ranges]
        return rows

    def add_types(self, kinds):
        self._add_chips((kind for kind in views.CATEGORY_COLOUR if kind in kinds), self.chips)

    def add_ages(self, bands):
        self._add_chips(bands, self.age_chips)

    def add_suffixes(self, suffixes):
        self._add_chips(list(suffixes), self.suffix_chips)

    def toggle_suffix(self, suffix):
        """Show every file of one extension, subfolders included, or stop doing so."""
        self._add_chips([suffix], self.suffix_chips)
        self.suffix_chips[suffix].click()

    def _add_chips(self, labels, chips):
        grid = self.layout()
        grid.removeWidget(self.clear)
        for label in labels:
            if label in chips:
                continue
            chip = action_ui.FramedButton(label, objectName="typeChip", checkable=True, variant="secondary")
            chip.setAccessibleName(label)
            chip.clicked.connect(self.refresh)
            i = len(self.chips) + len(self.age_chips) + len(self.suffix_chips)
            chips[label] = chip
            grid.addWidget(chip, i // 2 + 3, i % 2)
        i = len(self.chips) + len(self.age_chips) + len(self.suffix_chips)
        grid.addWidget(self.clear, i // 2 + 3, i % 2, 1, 2 - i % 2)

    def reset(self):
        for chip in (*self.chips.values(), *self.age_chips.values(), *self.suffix_chips.values()):
            chip.setChecked(False)
        self.ranges.clear()
        if self.name.text():
            self.name.clear()
        else:
            self.refresh()

    def refresh(self):
        self.types = {k for k, b in self.chips.items() if b.isChecked()}
        self.ages = {k for k, b in self.age_chips.items() if b.isChecked()}
        self.suffixes = {k for k, b in self.suffix_chips.items() if b.isChecked()}
        self.clear.setEnabled(bool(self.types or self.ages or self.suffixes or self.ranges or self.name.text()))
        self.changed.emit()
        focus = self.window().focusWidget()
        self.apply()
        if focus and self.isAncestorOf(focus):
            focus.setFocus()


class FilterPills(QWidget):
    """What is filtering the listing, above it: press one to drop it."""

    def __init__(self, filters, theme):
        super().__init__(objectName="filterPills")
        self.filters = filters
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(10, 6, 10, 2)
        self.row.setSpacing(6)
        views.set_theme_style(self, Template("""
            QPushButton { background: $tint; color: $text_bright; border: 1px solid $tint_line;
                border-radius: $radius_btn; padding: 2px 10px; font-size: 12px; }
            #clearPills { background: transparent; border-color: transparent; color: $ring; }
            QPushButton:focus, #clearPills:focus { border-color: $ring; }
        """), theme)
        filters.changed.connect(self.refresh)
        self.hide()

    def refresh(self):
        while self.row.count():
            item = self.row.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        active = self.filters.active()
        for label, undo in active:
            pill = QPushButton(f"{label} ✕".replace("&", "&&"), self)
            pill.clicked.connect(lambda _=False, u=undo: u())
            self.row.addWidget(pill)
        if active:
            clear = QPushButton("Clear All", self, objectName="clearPills")
            clear.clicked.connect(lambda: self.filters.reset())
            self.row.addWidget(clear)
        self.row.addStretch(1)
        self.setVisible(bool(active))


def search_target(shell):
    view = shell.body() if shell else None
    if isinstance(view, QStackedWidget):
        view = view.currentWidget()
    if isinstance(view, (QPlainTextEdit, QTextEdit, QListWidget, QTableWidget, QTreeWidget)):
        return view
    if view:
        return view.findChild(QTableWidget) or view.findChild(QListWidget, "folderGallery")


def matches(view, query):
    if not query:
        return
    if isinstance(view, (QPlainTextEdit, QTextEdit)):
        cursor = QTextCursor(view.document())
        while True:
            cursor = view.document().find(query, cursor)
            if cursor.isNull():
                return
            yield cursor
    else:
        flags = Qt.MatchContains
        if isinstance(view, QTreeWidget):
            flags |= Qt.MatchRecursive
        columns = view.columnCount() if isinstance(view, QTreeWidget) else 1
        for col in range(columns):
            items = (
                view.findItems(query, flags, col)
                if isinstance(view, QTreeWidget)
                else view.findItems(query, flags)
            )
            for item in items:
                index = (
                    view.indexFromItem(item, col)
                    if isinstance(view, QTreeWidget)
                    else view.indexFromItem(item)
                )
                if isinstance(view, QTableWidget) and view.isRowHidden(index.row()):
                    continue
                yield QPersistentModelIndex(index)


def reveal(view, hit):
    if isinstance(hit, QTextCursor):
        if isinstance(view, (QPlainTextEdit, QTextEdit)) and hit.document() == view.document():
            view.setTextCursor(hit)
            view.ensureCursorVisible()
    elif hit.isValid() and view and hit.model() == view.model():
        index = QModelIndex(hit)
        if isinstance(view, QTreeWidget):
            parent = index.parent()
            while parent.isValid():
                view.expand(parent)
                parent = parent.parent()
        view.setCurrentIndex(index)
        view.scrollTo(index)


class TreeMap(QWidget):
    """Partition the available space by the size of each top-level entry."""

    def __init__(self, open_child, theme):
        super().__init__()
        self.open_child = open_child
        self.theme = theme
        self.tiles = []
        self.setMouseTracking(True)
        self.setAccessibleName("Folder Treemap")
        self.sizes = None

    def set_sizes(self, sizes):
        rows = sorted(((size, name) for name, size in sizes.items() if size), reverse=True)
        self.sizes = rows[:80]
        if len(rows) > 80:
            self.sizes.append((sum(n for n, _ in rows[80:]), None))
        self.update()

    def paintEvent(self, event):
        from qv.app.window import _guess_mime
        from qv.preview.views import CATEGORY_COLOUR, category_of, human_size, mark

        self.tiles = []
        painter = QPainter(self)
        painter.setPen(QColor(self.theme["text_dim"]))
        if not self.sizes:
            painter.drawText(
                self.rect(),
                Qt.AlignCenter,
                "Counting…" if self.sizes is None else "No files with content",
            )
            return

        metrics = painter.fontMetrics()
        for rect, size, name in gauges.tiles(self.rect().adjusted(6, 6, -6, -6), self.sizes):
            tile = rect.adjusted(1, 1, -1, -1)
            if tile.isEmpty():
                continue
            label = name or "Other Files"
            size_text = human_size(size)
            self.tiles.append((tile, name, size_text))
            colour = QColor(mark(CATEGORY_COLOUR[category_of(label, _guess_mime(label))], self.theme))
            painter.fillRect(tile, QColor(self.theme["surface_head"]))
            painter.fillRect(tile.left(), tile.top(), tile.width(), min(4, tile.height()), colour)
            if tile.width() < 40 or tile.height() < metrics.height() + 4:
                continue
            painter.setPen(QColor(self.theme["text"]))
            text = metrics.elidedText(label, Qt.ElideMiddle, tile.width() - 14)
            if tile.height() > 48 and metrics.horizontalAdvance(size_text) <= tile.width() - 14:
                text += "\n" + size_text
            painter.drawText(tile, Qt.AlignCenter, text)
        painter.end()

    def tile_at(self, pos):
        return next(((name, size) for rect, name, size in self.tiles if rect.contains(pos)), (None, ""))

    def mouseMoveEvent(self, event):
        import html

        name, size = self.tile_at(event.position().toPoint())
        self.setToolTip(html.escape(name or "Other Files") + " · " + size if size else "")

    def mouseDoubleClickEvent(self, event):
        name, _ = self.tile_at(event.position().toPoint())
        if name:
            self.open_child(name)


def breadcrumbs(window, shell, path):
    from pathlib import Path

    from PySide6.QtWidgets import QMenu

    if not path or window._snapshot or window._scratch_path:
        return
    origin = Path(window.archive_origin(path))
    buttons = []

    class PathBar(QFrame):
        def event(self, event):
            if event.type() in (QEvent.Resize, QEvent.LayoutRequest, QEvent.Show) and buttons:
                space = self.width() - 65 - min(180, max(86, self.fontMetrics().horizontalAdvance(origin.name)))
                if not shell.zoom.isHidden():
                    space -= shell.zoom.sizeHint().width()
                widths = [min(b.maximumWidth(), b.sizeHint().width()) + 18 for b, _ in buttons]
                if len(parents) > len(buttons) or sum(widths) > space:
                    space -= more.sizeHint().width() + 3
                for (button, sep), width in zip(reversed(buttons), reversed(widths)):
                    space -= width
                    button.setVisible(space >= 0)
                    sep.setVisible(space >= 0)
                more.setVisible(len(parents) > len(buttons) or buttons[0][0].isHidden())
            return super().event(event)

    bar = shell.path_bar = PathBar()
    bar.setObjectName("pathBar")
    bar.setAccessibleName("Preview Path")
    bar.setMinimumHeight(30)
    bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    views.set_theme_style(bar, Template("""
        #pathBar { border-top: 1px solid $line; background: $card; }
        #pathBar > QPushButton { background: transparent; color: $text_dim; padding: 2px 3px;
            border: 1px solid transparent; border-radius: $radius_btn; min-height: 18px; }
        #pathBar > QPushButton:hover { color: $text; background: $tint; }
        #pathBar > QPushButton:focus { border-color: $ring; }
        #pathBar > QPushButton::menu-indicator { image: none; width: 0; }
        #pathBar QLabel { color: $text; }
    """), shell.theme)
    row = QHBoxLayout(bar)
    row.setContentsMargins(10, 1, 16, 1)
    row.setSpacing(3)
    parents = list(reversed(origin.parents))
    folder_icon = window._file_icon("", True)

    def jump(folder):
        window.show_files([str(folder)])

    if parents:
        more = QPushButton("…")
        more.setAccessibleName("Parent Folders")
        more.setToolTip("Parent Folders")
        more.setMinimumWidth(24)
        menu = QMenu(more)
        menu.setToolTipsVisible(True)

        def populate():
            menu.clear()
            visible = sum(not b.isHidden() for b, _ in buttons)
            for folder in origin.parents[visible:]:
                label = menu.fontMetrics().elidedText(str(folder), Qt.ElideLeft, 360)
                action = menu.addAction(folder_icon, label.replace("&", "&&"))
                action.setData(str(folder))
                action.setToolTip(str(folder))

        menu.aboutToShow.connect(populate)
        menu.triggered.connect(lambda action: jump(action.data()))
        more.setMenu(menu)
        row.addWidget(more)
    for folder in parents[-4:]:
        button = QPushButton((folder.name or "/").replace("&", "&&"))
        button.setAccessibleName(str(folder))
        button.setIcon(folder_icon)
        button.setToolTip(str(folder))
        button.setMaximumWidth(145)
        button.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        button.clicked.connect(lambda checked=False, p=folder: jump(p))
        row.addWidget(button)
        separator = QLabel("›")
        row.addWidget(separator)
        buttons.append((button, separator))
    icon = bar.current_icon = QLabel()
    icon.setAlignment(Qt.AlignCenter)
    current = folder_icon if window.current_kind == "folder" else window._file_icon(str(origin))
    icon.setPixmap(current.pixmap(16, 16))
    row.addWidget(icon)
    row.addWidget(views.FitLabel(origin.name or "/"), 1)
    row.addWidget(shell.zoom)
    shell.layout().addWidget(bar)


class FolderPeek(QFrame):
    """A mouse-transparent preview that lives only as long as its folder view."""

    def __init__(self, view, request, artwork, shell=None):
        super().__init__(view if isinstance(view, TreeMap) else view.viewport())
        self.hide()
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setObjectName("selectionPreview" if shell is not None else "folderPeek")
        self.setAccessibleName("File Preview")
        self.view = view
        self.request = request
        self.artwork = artwork
        self.destroyed.connect(self.request.cancel)
        self.path = None
        self.delay = QTimer(self, singleShot=True, interval=500)
        self.delay.timeout.connect(self.preview)
        views.set_theme_style(self, Template("""
            #peek { background: $popover; border: 1px solid $popover_border; border-radius: $radius_panel; }
            #peek QLabel { color: $text; background: transparent; border: none; }
            #peek #excerpt { background: $bg; border-radius: $radius_btn; font: 12px monospace; padding: 6px; }
            #peek #size { color: $text_faint; }
        """.replace("#peek", "#" + self.objectName())), request.window.theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 9, 9, 9)
        self.content = QLabel()
        self.content.setObjectName("excerpt")
        self.content.setTextFormat(Qt.PlainText)
        self.content.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        layout.addWidget(self.content, 1)
        row = QHBoxLayout()
        self.name = views.FitLabel("")
        self.size_label = QLabel()
        self.size_label.setObjectName("size")
        row.addWidget(self.name, 1)
        row.addWidget(self.size_label)
        layout.addLayout(row)
        self.docked = shell is not None
        if self.docked:
            self.setFixedHeight(190)
            self.setFixedWidth(shell.side_width)
            shell.side_resized.connect(self.setFixedWidth)
            shell._side_lay.insertWidget(0, self)
            view.destroyed.connect(self.deleteLater)
            shell.side_toggled.connect(self.toggle_side)
            self.delay.setInterval(180)
            def selected(item, _previous):
                self.reset()
                self.path = request.window._folder_item_path(item)
                if self.path:
                    self.delay.start()
            view.currentItemChanged.connect(selected)
            selected(view.currentItem(), None)
            return
        view.setMouseTracking(True)
        view.installEventFilter(self)
        if isinstance(view, QAbstractItemView):
            view.viewport().installEventFilter(self)
            # Window shortcuts and search can move the selection without a view key event.
            view.selectionModel().currentChanged.connect(self.reset)
            view.verticalScrollBar().valueChanged.connect(self.reset)
            view.horizontalScrollBar().valueChanged.connect(self.reset)
            view.model().layoutChanged.connect(self.reset)

    def toggle_side(self, visible):
        self.setVisible(visible and self.path is not None and not self.delay.isActive())

    def reset(self):
        self.path = None
        self.delay.stop()
        self.request.cancel()
        self.hide()

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.MouseMove and obj is self.parentWidget():
            pos = event.position().toPoint()
            window = self.request.window
            if isinstance(self.view, TreeMap):
                name, _ = self.view.tile_at(pos)
                path = os.path.join(window.current_path, name) if name else None
            else:
                path = window._folder_item_path(self.view.itemAt(pos))
            if event.buttons() or path != self.path:
                self.reset()
                if path and not event.buttons():
                    self.path = path
                    self.delay.start()
            self.pos_in_view = pos
        elif kind == QEvent.ToolTip and self.path and (self.isVisible() or self.delay.isActive()):
            return True
        elif kind in (QEvent.Leave, QEvent.Hide, QEvent.Resize, QEvent.Wheel, QEvent.MouseButtonPress,
                      QEvent.KeyPress, QEvent.WindowDeactivate):
            self.reset()
        return False

    def preview(self):
        path = self.path
        window = self.request.window
        from qv.app.window import SETTINGS
        from qv.desktop import config
        if not path or (self.docked and (window._folder_view is not self.view or window._shell is None)):
            return
        if config.sensitive(path, SETTINGS):
            return self.reset()
        try:
            info = os.lstat(path)
        except OSError:
            return self.reset()
        if not stat.S_ISREG(info.st_mode):
            return self.reset()
        if not self.docked and not self.position_popup():
            return
        name = os.path.basename(path)
        self.name.setText(name)
        self.size_label.setText(views.human_size(info.st_size))
        self.content.setAlignment(Qt.AlignCenter)
        self.content.setPixmap(window._file_icon(name).pixmap(64, 64))
        self.setVisible(not self.docked or window._shell.side_btn.isChecked())
        self.raise_()
        self.load(window, path, name)

    def position_popup(self):
        bounds = self.parentWidget().rect().adjusted(6, 6, -6, -6)
        x, y = self.pos_in_view.x(), self.pos_in_view.y()
        anchor = QRect(x, y, 1, 1)
        if isinstance(self.view, QAbstractItemView):
            anchor = self.view.visualItemRect(self.view.itemAt(self.pos_in_view))
        left, right = anchor.left() - bounds.left(), bounds.right() - anchor.right()
        above, below = anchor.top() - bounds.top(), bounds.bottom() - anchor.bottom()
        width, height = min(360, bounds.width()), min(258, bounds.height())
        if max(left, right) >= 368 or (max(above, below) < 180 and max(left, right) >= 180):
            width = min(width, max(left, right) - 8)
            x = anchor.right() + 8 if right >= left else anchor.left() - width - 8
            y = max(bounds.top(), min(y - height // 2, bounds.bottom() - height + 1))
        else:
            height = min(height, max(above, below) - 8)
            x = max(bounds.left(), min(x - width // 2, bounds.right() - width + 1))
            y = anchor.bottom() + 8 if below >= above else anchor.top() - height - 8
        if width < 150 or height < 100:
            return
        self.setGeometry(x, y, width, height)
        return True

    def load(self, window, path, name):
        kind, _ = window.classify(path)
        receive = self.show_image
        if kind in ("image", "svg", "anim"):
            job = dict(op="image", max_w=720, max_h=440, raw=False)
        elif kind in ("pdf", "epub"):
            job = dict(op=kind, name=name, page_w=360, max_pages=1)
        elif kind == "video" or (kind == "audio" and self.artwork):
            job = dict(op="av_info", kind="poster")
        elif kind in ("text", "json", "csv", "html", "markdown", "archive"):
            job = dict(op="archive" if kind == "archive" else "text", name=name, limit=4096)
            receive = self.show_text
        else:
            return
        self.request.start(path, dict(job, hover=True), receive, lambda ok, error: None)

    def show_image(self, data):
        image = QImage.fromData(data)
        if not image.isNull():
            self.content.setPixmap(QPixmap.fromImage(image).scaled(
                self.content.contentsRect().size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def show_text(self, data):
        try:
            doc = json.loads(data)
            if "entries" in doc:
                text = "\n".join(entry[0] for entry in doc["entries"][:16]) or "Empty Archive"
            else:
                text = doc["text"]
        except (ValueError, KeyError, IndexError, TypeError, RecursionError):
            return
        if isinstance(text, str):
            self.content.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            self.content.setText(text[:4096] or "Empty File")
