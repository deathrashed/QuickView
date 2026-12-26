"""QuickView controls shared by Settings and Setup."""
import json
from string import Template
import sys

from PySide6.QtCore import QEvent, QPoint, QProcess, QSortFilterProxyModel, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListView,
                               QListWidget, QListWidgetItem, QPushButton, QRadioButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout)

from qv.desktop import code_themes
from qv.desktop import keycaps, theme


def action_button(text="", variant="outline"):
    button = QPushButton(text)
    button.setProperty("variant", variant)
    return button


class Pairs(QGridLayout):
    """Two label/control pairs per row, keeping the keyboard order left to right."""
    def __init__(self):
        super().__init__()
        self.setColumnStretch(0, 1)
        self.setColumnStretch(1, 1)
        self.setHorizontalSpacing(32)
        self.setVerticalSpacing(5)

    def addRow(self, label, widget):
        row, column = divmod(self.count(), 2)
        field = QHBoxLayout()
        field.setSpacing(6)
        title = QLabel(label)
        title.setWordWrap(True)
        title.setBuddy(widget)
        field.addWidget(title, 1)
        field.addWidget(widget)
        self.addLayout(field, row, column)


class ChoiceGroup(QFrame):
    """One tab stop and one stored value, with all choices visible."""
    currentIndexChanged = Signal(int)

    def __init__(self):
        super().__init__(objectName="choices")
        self.values = []
        self.group = QButtonGroup(self)
        self.group.idToggled.connect(self.changed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)

    def addItem(self, name, data):
        button = QRadioButton(name)
        self.group.addButton(button, len(self.values))
        self.values.append(data)
        self.layout().addWidget(button)

    def findData(self, value):
        return self.values.index(value) if value in self.values else -1

    def setCurrentIndex(self, index):
        if button := self.group.button(index):
            button.setChecked(True)

    def currentData(self):
        return self.values[self.group.checkedId()]

    def changed(self, index, checked):
        if checked:
            self.setFocusProxy(self.group.button(index))
            self.currentIndexChanged.emit(index)


class SearchCombo(QComboBox):
    """Filter a separate list so typing never changes the staged setting."""
    popup = None

    def build_popup(self):
        self.popup = QFrame(self, Qt.Popup, objectName="choicePopup")
        # Qt popup windows need a local stylesheet to paint the inherited palette.
        self.popup.setStyleSheet("QFrame#choicePopup { border-style: solid; }")
        self.popup.setAccessibleName(self.accessibleName())
        layout = QVBoxLayout(self.popup)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)
        self.query = QLineEdit(objectName="search", placeholderText="Filter Options")
        self.query.setAccessibleName("Filter " + self.accessibleName())
        self.query.setClearButtonEnabled(True)
        layout.addWidget(self.query)
        self.options = QListView()
        self.options.setAccessibleName(self.accessibleName())
        self.options.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.options.setFocusPolicy(Qt.NoFocus)
        self.proxy = QSortFilterProxyModel(self.options)
        self.proxy.setSourceModel(self.model())
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.options.setModel(self.proxy)
        layout.addWidget(self.options)
        self.empty = QLabel("No Matches", objectName="note", alignment=Qt.AlignCenter)
        layout.addWidget(self.empty, 1)
        self.query.textChanged.connect(self.filter_options)
        self.query.returnPressed.connect(lambda: self.choose(self.options.currentIndex()))
        self.query.installEventFilter(self)
        self.options.clicked.connect(self.choose)

    def filter_options(self, text):
        self.proxy.setFilterFixedString(text)
        self.options.setCurrentIndex(self.proxy.index(0 if text else self.currentIndex(), 0))
        self.empty.setVisible(not self.proxy.rowCount())
        self.options.setVisible(bool(self.proxy.rowCount()))

    def choose(self, index):
        if index.isValid() and index.flags() & Qt.ItemIsEnabled:
            row = self.proxy.mapToSource(index).row()
            self.hidePopup()
            self.setCurrentIndex(row)
            self.activated.emit(row)

    def showPopup(self):
        if self.count() < 8:
            return super().showPopup()
        if not self.popup:
            self.build_popup()
        popup = self.popup
        self.query.clear()
        self.filter_options("")
        screen = self.screen().availableGeometry()
        popup.resize(min(screen.width(), max(270, self.width())),
                     min(screen.height(), 60 + 28 * min(9, self.count())))
        anchor = self.mapToGlobal(QPoint(0, self.height() + 3))
        if anchor.y() + popup.height() > screen.bottom():
            anchor.setY(max(screen.top(), self.mapToGlobal(QPoint()).y() - popup.height() - 3))
        anchor.setX(max(screen.left(), min(anchor.x(), screen.right() - popup.width())))
        popup.move(anchor)
        popup.show()
        self.query.setFocus()

    def hidePopup(self):
        if self.popup:
            self.popup.hide()
        super().hidePopup()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress and isinstance(obj, QLineEdit):
            if event.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_PageUp, Qt.Key_PageDown):
                self.options.keyPressEvent(event)
                return True
            if event.key() == Qt.Key_Escape:
                self.hidePopup()
                return True
        return super().eventFilter(obj, event)


class CheckBox(QCheckBox):
    def currentData(self):
        return "on" if self.isChecked() else "off"

    def hitButton(self, point):
        # Include the focus ring and padding in the clickable target.
        return self.rect().contains(point)


class CheckGrid(QGridLayout):
    def addRow(self, label, widget):
        widget.setText(label)
        self.addWidget(widget, *divmod(self.count(), 4))


class Switch(CheckBox):
    def __init__(self, value):
        super().__init__()
        self.numeric = isinstance(value, int)
        self.setChecked(value in (1, "on"))
        self.setFixedSize(42, 26)
        self.setCursor(Qt.PointingHandCursor)

    def currentData(self):
        return int(self.isChecked()) if self.numeric else self.currentText().lower()

    def currentText(self):
        return "On" if self.isChecked() else "Off"

    def paintEvent(self, event):
        c = self.window().control_colours
        painter = QPainter(self)
        painter.scale(self.width() / 42, self.height() / 26)
        painter.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.42)
        if self.hasFocus():
            painter.setPen(QColor(c["text"]))
            painter.drawRoundedRect(1, 1, 40, 24, 12, 12)
        painter.setPen(Qt.NoPen)
        fill = QColor(c["active"] if self.isChecked() else c["scroll_handle"])
        painter.setBrush(fill.lighter(115) if self.underMouse() else fill)
        painter.drawRoundedRect(4, 4, 34, 18, 9, 9)
        painter.setBrush(QColor(c["on_active"] if self.isChecked() else theme.accent_ink(fill.name())))
        painter.drawEllipse(22 if self.isChecked() else 6, 6, 14, 14)


class Checks(QTreeWidget):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("Preview Support")
        self.setHeaderLabels(["Component", "Status"])
        self.setRootIsDecorated(False)
        self.setAlternatingRowColors(True)
        self.setUniformRowHeights(True)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.setMinimumHeight(245)

    def populate(self, rows, colours):
        self.clear()
        ok = theme.icon("circle-check", colours["ok"])
        warn = theme.icon("circle-alert", colours["warn"])
        for name, state in rows:
            item = QTreeWidgetItem(self, [name, state])
            item.setToolTip(0, name)
            item.setIcon(1, warn if state == "Unavailable" else ok)

    def filter_missing(self, missing):
        for row in range(self.topLevelItemCount()):
            item = self.topLevelItem(row)
            item.setHidden(missing and item.text(1) != "Unavailable")

    def text(self):
        return "\n".join(f"{item.text(0)}  ·  {item.text(1)}"
                         for item in (self.topLevelItem(i) for i in range(self.topLevelItemCount())))


BUTTON_STYLE = """
QPushButton, QPushButton[variant] { background: $surface; color: $text; border: 1px solid $border;
    border-radius: $radius_btn; min-height: 22px; padding: 2px 10px; }
QPushButton[variant="outline"] { background: $bg; }
QPushButton[variant="secondary"] { background: $btn; }
QPushButton[variant="ghost"] { background: transparent; border-color: transparent; }
QPushButton:enabled:hover { background: $btn_hover; }
QPushButton[variant="outline"]:enabled:hover { background: $surface; }
QPushButton[variant="destructive"] { background: $bg; color: $text_bright; border-color: $danger; }
QPushButton[variant="destructive"]:enabled:hover { background: $bg_alt; }
QPushButton:checked, QPushButton[variant="default"]:enabled, QPushButton#primary:enabled {
    background: $active; color: $on_active; font-weight: 600; }
QPushButton#primary { min-width: 60px; }
QPushButton:disabled { background: $surface_alt; color: $text_muted; border-color: $border; }
QPushButton:pressed { border-color: $text_bright; }
QPushButton:focus { border-color: $ring; }
QPushButton[variant="default"]:enabled:hover, QPushButton#primary:enabled:hover,
QPushButton[variant="default"]:focus, QPushButton#primary:focus,
QPushButton:checked:focus { border-color: $on_active; }
QPushButton[variant="default"]:pressed, QPushButton#primary:pressed {
    background: $on_active; color: $active; border-color: $active; }
"""

STYLE = Template("""
QDialog#preferences, QWidget#page, QScrollArea { background: $bg; color: $text; }
QScrollArea { border: 1px solid transparent; }
QScrollArea:focus { border-color: $text_faint; }
QFrame#rail { background: $bg_alt; border-right: 1px solid $line; }
QFrame#header { background: $bg; border-bottom: 1px solid $line; }
QFrame#footer { background: $bg_alt; border-top: 1px solid $line; }
QLabel, QCheckBox { color: $text; background: transparent; }
QCheckBox { border: 1px solid transparent; border-radius: 4px; padding: 3px 4px; min-height: 16px; }
QCheckBox#integration { spacing: 0; padding: 3px; min-height: 16px; }
QCheckBox:hover { background: $tree_hover; }
QLabel#heading { font-size: 20px; font-weight: 600; color: $text_bright; }
QLabel#section { color: $text_bright; font-weight: 600; font-size: 14px; }
QLabel#column { color: $text_soft; font-weight: 600; padding-bottom: 6px; }
QFrame#rule { background: $line; }
QLabel#note, QLabel#pending { color: $text_faint; font-size: 12px; }
QLabel#info { color: $text; font-size: 12px; background: $surface;
    border: 1px solid $border; border-radius: $radius_btn; padding: 8px 10px; }
QLabel#status { color: $text; }
QFrame#choices, QFrame#choicePopup { background: $surface_alt; border: 1px solid $input_border;
    border-radius: $radius_btn; }
QFrame#choices QRadioButton { background: transparent; color: $text_soft; spacing: 0;
    padding: 3px 9px; border: 1px solid transparent; border-radius: 4px; }
QFrame#choices QRadioButton::indicator { width: 0; height: 0; background: transparent; border: none; }
QFrame#choices QRadioButton:hover { background: $btn; color: $text; }
QFrame#choices QRadioButton:checked { background: $sel_tree; color: $sel_text; }
QFrame#choices QRadioButton:focus { border-color: $text_faint; }
QFrame#choices QRadioButton:disabled { color: $text_muted; }
QTabWidget::pane { background: $bg; border: 1px solid $border; border-radius: $radius_btn; }
QTabBar::tab { background: $surface; color: $text; padding: 5px 12px;
    border: 1px solid $border; border-radius: $radius_btn; }
QTabBar::tab:hover { background: $btn_hover; }
QTabBar::tab:selected { background: $bg; color: $text_bright; }
QTabBar::tab:focus { border-color: $ring; }
QFrame#choicePopup QListView { border: none; background: transparent; color: $text; outline: none; }
QFrame#choicePopup QListView::item { padding: 4px 7px; border-radius: 4px; }
QFrame#choicePopup QListView::item:hover { background: $btn_hover; }
QFrame#choicePopup QListView::item:selected { background: $sel_tree; color: $sel_text; }
QListWidget, QTreeWidget, QPlainTextEdit { background: $bg_alt; alternate-background-color: $surface_alt;
    border-radius: $radius_btn; border: 1px solid $line; color: $text; selection-background-color: $sel_tree;
    selection-color: $sel_text; }
QPlainTextEdit[codeSample="true"] { padding: 4px 8px; }
QListWidget#nav, QListWidget#results { border: none; outline: none; }
QListWidget::item { padding: 4px 9px; min-height: 21px; border: 1px solid transparent; border-radius: $radius_btn; }
QListWidget#nav::item { padding: 0 9px; min-height: 30px; }
QListWidget::item:hover { background: $tree_hover; }
QListWidget::item:selected, QTreeWidget::item:selected { background: $sel_tree; color: $sel_text; }
QListWidget#nav::item:selected { border-color: $border; font-weight: 600; }
QListWidget:focus::item:selected { border-color: $ring; }
QTreeWidget::item { padding: 2px 8px; }
QHeaderView::section { background: $surface_head; color: $text; border: none; border-bottom: 1px solid $line;
    padding: 6px 9px; font-weight: 600; }
QComboBox, QSpinBox, QKeySequenceEdit, QLineEdit#search {
    background: $surface_alt; color: $text; border: 1px solid $border; border-radius: $radius_btn;
    padding: 1px 7px; min-height: 22px; selection-color: $sel_text; selection-background-color: $sel_tree; }
QLineEdit#search { background: $bg; placeholder-text-color: $text_muted; min-height: 24px; padding: 4px 9px; }
QKeySequenceEdit QLineEdit { background: $surface_alt; color: $text; border: 1px solid $input_border;
    border-radius: $radius_btn; padding: 2px 7px; }
QComboBox { padding-right: 0; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: center right;
    background: transparent; border: none; border-left: 1px solid $line; width: 24px; }
QComboBox::down-arrow { image: url("$icons/chevron-down.svg"); width: 17px; height: 17px; }
""" + theme.POPUPS + theme.STEPPERS + """
QComboBox:disabled, QSpinBox:disabled, QCheckBox:disabled { color: $text_muted; }
QComboBox:hover, QSpinBox:hover, QLineEdit#search:hover { border-color: $text_muted; }
QComboBox:focus, QSpinBox:focus,
QCheckBox:focus, QKeySequenceEdit QLineEdit:focus, QLineEdit#search:focus, QPlainTextEdit:focus { border-color: $ring; }
QLineEdit#search[invalid="true"], QKeySequenceEdit QLineEdit[invalid="true"] { border-color: $danger; }
QPushButton#demo { font-size: 18px; min-height: 200px; border-radius: $radius_panel; background: $bg_alt; }
QPushButton#demo:checked { background: $bg; color: $text; }
""" + BUTTON_STYLE + keycaps.STYLE)


class ThemeBrowser(QDialog):
    """Search on demand, then choose one colour variant from a VSIX or JSON file."""
    def __init__(self, parent, target="shiki_theme"):
        super().__init__(parent)
        self.target = target
        self.setWindowTitle("App Themes" if target == "panel_theme" else "Syntax Themes")
        self.resize(590, 420)
        self.setObjectName("preferences")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        self.query = QLineEdit()
        self.query.setObjectName("search")
        self.query.setAccessibleName("Search Open VSX")
        self.query.setPlaceholderText("Search Open VSX  ·  Catppuccin, Nord, Dracula…")
        search = action_button("Search", "secondary")
        search.setDefault(True)
        search.clicked.connect(lambda: self.run("search", self.query.text().strip()))
        row = QHBoxLayout()
        row.addWidget(self.query)
        row.addWidget(search)
        layout.addLayout(row)
        self.list = QListWidget()
        self.list.setAccessibleName("Themes")
        layout.addWidget(self.list, 1)
        self.status = QLabel("Search sends your query to Open VSX. Only theme colours are imported.")
        self.status.setObjectName("note")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        local = action_button("Import File")
        local.clicked.connect(self.import_file)
        actions.addWidget(local)
        actions.addStretch()
        cancel = action_button("Cancel")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        self.choose = action_button("Download", "default")
        self.choose.setObjectName("primary")
        self.choose.setEnabled(False)
        self.choose.clicked.connect(self.pick)
        self.list.itemActivated.connect(self.pick)
        actions.addWidget(self.choose)
        layout.addLayout(actions)
        self.job = QProcess(self)
        self.job.finished.connect(self.complete)
        self.job.errorOccurred.connect(self.failed)
        self.finished.connect(lambda: self.job.kill())
        self.timeout = QTimer(self, singleShot=True, interval=20000)
        self.timeout.timeout.connect(self.job.kill)

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import Theme", "", "VS Code Themes (*.vsix *.json *.jsonc)")
        if path:
            self.run("file", path)

    def run(self, action, value):
        if self.job.state() != QProcess.NotRunning:
            return
        self.searching = action == "search"
        self.list.clear()
        self.choose.setEnabled(False)
        self.status.setText("Searching Open VSX…" if self.searching else "Reading themes…")
        self.job.start(sys.executable, ["-IS", code_themes.__file__, action, value])
        self.timeout.start()

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.timeout.stop()
            self.status.setText("Could not start the theme reader.")

    def complete(self, rc, _status):
        self.timeout.stop()
        if rc:
            error = bytes(self.job.readAllStandardError()).decode(errors="replace").strip()
            self.status.setText(error[:200] or "Theme request timed out. Try again.")
            return
        rows = json.loads(bytes(self.job.readAllStandardOutput()))
        for row in rows:
            title, value = row if self.searching else (row["name"] + "  ·  " + row["type"].title(), row)
            item = QListWidgetItem(title, self.list)
            item.setData(Qt.UserRole, value)
        self.list.setCurrentRow(0)
        self.choose.setEnabled(bool(rows))
        self.choose.setText("Download" if self.searching else "Use Theme")
        if self.searching:
            self.status.setText("Choose a pack to see its variants." if rows else "No matching themes.")
        else:
            self.status.setText("Choose a variant to preview. Apply saves it locally.")

    def pick(self):
        if item := self.list.currentItem():
            value = item.data(Qt.UserRole)
            if self.searching:
                self.run("download", value)
            else:
                self.parent().use_theme(value, self.target)
                self.accept()
