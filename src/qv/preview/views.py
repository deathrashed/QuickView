# QuickView — a Quick Look style file previewer for KDE Plasma.
# Copyright (C) 2026 Mustapha Alioglou
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the
# Free Software Foundation, either version 3 of the License, or (at your
# option) any later version. This program is distributed WITHOUT ANY
# WARRANTY; see the LICENSE file, or <https://www.gnu.org/licenses/>.

"""The furniture the rich views share.

Every view that knows something about its file — a folder, an archive, a
source file, a JSON document — is laid out the same way: a stats bar along
the top (what it is, in numbers, and which way to look at it), the view
itself, an inspector down the right that can be folded away, and a status
line along the bottom. Building that once here keeps them looking like one
application rather than nine.

Nothing in this module reads a file. It is handed numbers and strings that
were worked out in the jail (or, for a folder, from a directory listing)
and only draws them.
"""

import html
import math
import os
import re
from collections import Counter
from contextlib import contextmanager
from string import Template

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPropertyAnimation, QRect, QRectF, QSignalBlocker, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics, QColor, QFont, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QStyleOptionButton, QStylePainter,
    QApplication, QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFrame, QGridLayout, QHeaderView, QHBoxLayout, QLabel,
    QMenu, QPushButton, QScrollArea, QSizePolicy, QStyle, QStyledItemDelegate,
    QStackedLayout, QStyleOptionViewItem, QTabWidget, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from qv.desktop import config
from qv.desktop import theme as palette
from qv.desktop.theme import ICONS, POPUPS, STEPPERS, checkbox_style, icon as control_icon, interface_style
from qv.desktop.theme import set_theme_style as set_theme_style
from qv.preview import action_ui, gauges, layout as preview_layout
from qv.preview.code_view import CodeView as CodeView
from qv.preview.image_views import ImageCanvas as ImageCanvas, ImageView as ImageView
from qv.preview.primitives import Alert as Alert, Badge as Badge, Button as Button, Card as Card, EmptyState as EmptyState
from qv.preview.tool_panel import ToolPanel

QWIDGETSIZE_MAX = 16777215  # Qt's "no limit", not exposed by PySide
SIDE_WIDTH = 344
MAIN_MIN = 320  # below this beside the sidebar, a preview is too narrow to use


class PinButton(QPushButton):
    def __init__(self):
        super().__init__()
        self.setObjectName("tocBtn")
        self.setFixedSize(24, 24)
        self.setCheckable(True)
        self.toggled.connect(self._label)
        self._label(False)

    def _label(self, checked):
        action = "Unpin Window" if checked else "Pin Window"
        self.setAccessibleName(action)
        self.setToolTip(action)


class Toast(QLabel):
    tones = {"success": "ok", "failure": "toast_failure", "error": "warn",
             "followup": "toast_followup", "info": "ring", "busy": "ring"}

    def __init__(self, panel):
        super().__init__(panel)
        self.symbol = QIcon()
        self.outcome = None
        self.action_button = Button(variant="outline", size="xs")
        self.action_button.setParent(self)
        self.action_button.hide()
        self.action_button.clicked.connect(self._run_action)
        self._action = None
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setTextFormat(Qt.PlainText)
        self.setAlignment(Qt.AlignCenter)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.hide)
        self.spin = QTimer(self, interval=60)
        self.spin.timeout.connect(self.update)
        self.angle = 0
        self.drop = QPropertyAnimation(self, b"pos", self)
        self.drop.setEasingCurve(QEasingCurve.OutBack)
        self.drop.setDuration(220)
        self.hide()
        panel.installEventFilter(self)

    def refresh_icon(self, colours):
        if not self.outcome:
            return
        self.ink = colours[self.tones[self.outcome]]
        symbol = {"success": "circle-check", "info": "info", "followup": "clock-arrow-up"}.get(
            self.outcome, "circle-alert")
        self.symbol = QIcon() if self.outcome == "busy" else control_icon(symbol, self.ink)
        self.update()

    def show_message(self, text, tone="info", action=None):
        self.display(text, tone, getattr(self.window(), "theme", palette.QUICKLOOK), action)

    def _run_action(self):
        callback = self._action
        self.hide()
        if callback:
            callback()

    def display(self, note, outcome, theme, action=None):
        from PySide6 import QtGui
        self.setAccessibleName(note)
        self.setAccessibleDescription("Follow Up" if outcome == "followup" else outcome.title())
        busy = outcome == "busy"
        self.outcome = outcome
        self.refresh_icon(theme)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, action is None)
        self._action = action[1] if action else None
        button = self.action_button
        button.setVisible(action is not None)
        if action:
            button.setText(action[0].replace("&", "&&"))
            button.setAccessibleName(action[0])
            button.adjustSize()
        self._extra = button.width() + 8 if action else 0
        set_theme_style(self, Template(
            "QLabel { background: $popover; color: $text_bright;"
            " border: 1px solid $popover_border; border-radius: $radius_btn;"
            f" border-left: 2px solid ${self.tones[outcome]};"
            f" padding: 8px {14 + self._extra}px 8px 36px; font-size: 12.5px; font-weight: 500; }}"), theme)
        from qv.app.window import SETTINGS

        self.drop.stop()
        self._position()
        appearing = self.isHidden()
        self.show()
        self.raise_()
        if appearing and SETTINGS["reduced_motion"] != "on":
            self.drop.setStartValue(self.pos() - QPoint(0, 18))
            self.drop.setEndValue(self.pos())
            self.drop.start()
        if busy:  # it stays until the work reports back
            self.timer.stop()
            self.spin.start()
        else:
            self.spin.stop()
            self.timer.start(4500 if action or outcome in ("error", "failure", "followup") else 2300)
        if hasattr(QtGui, "QAccessibleAnnouncementEvent") and QtGui.QAccessible.isActive():
            QtGui.QAccessible.updateAccessibility(QtGui.QAccessibleAnnouncementEvent(
                self, f"{self.accessibleDescription()}. {note}"))

    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as painter:
            box = QRect(13, (self.height() - 16) // 2, 16, 16)
            if not self.spin.isActive():
                self.symbol.paint(painter, box)
                return
            self.angle = (self.angle + 24) % 360
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(QColor(self.ink), 2.5, Qt.SolidLine, Qt.RoundCap))
            painter.drawArc(box, -self.angle * 16, 250 * 16)

    def hideEvent(self, event):
        self._action = None
        self.spin.stop()
        super().hideEvent(event)

    def _position(self):
        panel = self.parentWidget()
        text = " ".join(self.accessibleName().splitlines())
        available = max(1, panel.width() - 98 - self._extra)
        metrics = self.fontMetrics()
        wrap = metrics.horizontalAdvance(text) > available
        self.setWordWrap(wrap)
        self.setText(metrics.elidedText(text, Qt.ElideRight, 2 * available))
        width = available + 58 + self._extra if wrap else self.sizeHint().width()
        self.resize(width, self.heightForWidth(width) if wrap else self.sizeHint().height())
        if self._action:
            button = self.action_button
            button.move(width - button.width() - 8, (self.height() - button.height()) // 2)
        top = 0
        shell = getattr(self.window(), "_shell", None)
        titlebar = getattr(self.window(), "titlebar", None)
        if shell and shell.isVisibleTo(panel) and shell.bar.isVisibleTo(panel):
            top = shell.bar.mapTo(panel, shell.bar.rect().bottomLeft()).y()
        elif titlebar and titlebar.isVisibleTo(panel):
            top = titlebar.mapTo(panel, titlebar.rect().bottomLeft()).y()
        self.move((panel.width() - self.width()) // 2, top + 10)

    def eventFilter(self, obj, event):
        if not self.isHidden() and event.type() in (QEvent.Resize, QEvent.Move, QEvent.Show, QEvent.Hide):
            self._position()
        return False


CHART_COLOURS = (palette.BLAZE, "#a3a3a3", palette.SCARLET, palette.ORANGE, "#787878",
                 palette.AMBER, palette.GRENADIER, "#cccccc", palette.STONE)
FIRE_RAMP = (palette.AMBER, palette.ORANGE, palette.BLAZE, palette.SCARLET, palette.GRENADIER)
CATEGORIES = (
    ("Images", palette.BLAZE), ("Video", palette.SCARLET), ("Audio", palette.GRENADIER),
    ("Documents", "#ececec"), ("Code", palette.AMBER), ("Data", "#a3a3a3"),
    ("Archives", "#858585"), ("Folders", "#c2c2c2"), ("Other", "#646464"),
)
CATEGORY_COLOUR = dict(CATEGORIES)


def mark(colour, panel):
    """A chart colour for this panel. The greys are drawn for a dark one, so a light one mirrors them."""
    ink = QColor(colour)
    if ink.hsvSaturation() or QColor(panel["bg"]).lightness() < 128:
        return colour
    grey = 255 - ink.red()
    return QColor(grey, grey, grey).name()


VALUE_COLOUR = {"Object": palette.AMBER, "Array": palette.SCARLET, "Null": "#858585",
                "Number": palette.BLAZE, "Boolean": palette.ORANGE, "String": "#c2c2c2"}

_DOC_EXT = {".pdf", ".epub", ".md", ".markdown", ".rst", ".txt", ".doc",
            ".docx", ".odt", ".rtf", ".pages", ".tex", ".ppt", ".pptx",
            ".odp", ".key"}
_DATA_EXT = {".json", ".jsonl", ".csv", ".tsv", ".xml", ".yaml", ".yml",
             ".toml", ".sqlite", ".db", ".parquet", ".xls", ".xlsx", ".ods",
             ".ini", ".conf", ".cfg"}
_CODE_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".rs", ".go", ".c", ".h",
             ".cpp", ".hpp", ".cc", ".java", ".kt", ".swift", ".rb", ".pl",
             ".lua", ".sh", ".bash", ".zsh", ".fish", ".php", ".cs", ".sql",
             ".html", ".htm", ".css", ".scss", ".vue", ".svelte", ".zig",
             ".nim", ".dart", ".r", ".m", ".mm", ".el", ".clj", ".hs",
             ".ex", ".exs", ".erl", ".ml", ".scala", ".nix"}
_ARCHIVE_EXT = {".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".xz", ".bz2",
                ".zst", ".lz", ".lzma", ".iso", ".deb", ".rpm", ".cab",
                ".jar", ".apk", ".appimage", ".dmg"}


def category_of(name: str, mime: str = "", is_dir: bool = False) -> str:
    """Which breakdown bucket a file falls in, from its name and mime type."""
    if is_dir:
        return "Folders"
    ext = os.path.splitext(name)[1].lower()
    if mime.startswith("image/"):
        return "Images"
    if mime.startswith("video/"):
        return "Video"
    if mime.startswith("audio/"):
        return "Audio"
    if ext in _ARCHIVE_EXT:
        return "Archives"
    if ext in _DATA_EXT:
        return "Data"
    if ext in _DOC_EXT or mime in ("application/pdf", "application/epub+zip"):
        return "Documents"
    if ext in _CODE_EXT or mime.startswith("text/x-"):
        return "Code"
    if mime.startswith("text/"):
        return "Documents"
    return "Other"


def archive_folders(rows):
    """Bound the additional tree nodes implied by member names, or use a flat list."""
    folders = set()
    for name, _, is_dir, *_ in rows:
        if name.count("/") > 64:
            return None
        parts = tuple(p for p in name.split("/") if p not in ("", "."))
        if not is_dir:
            parts = parts[:-1]
        while parts and parts not in folders:
            folders.add(parts)
            if len(folders) > 5000:
                return None
            parts = parts[:-1]
    return folders


def human_size(n) -> str:
    if not isinstance(n, (int, float)):
        return ""
    for unit in ("bytes", "kB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            if unit == "bytes":
                return f"{int(n)} bytes"
            return f"{n:.1f} {unit}" if n < 100 else f"{n:.0f} {unit}"
        n /= 1000


def plural(n: int, word: str) -> str:
    return f"{n:,} {word}" + ("" if n == 1 else "s")


STYLE = Template(POPUPS + STEPPERS + palette.BUTTON_VARIANTS + palette.PRIMITIVES + """
    #infoBar { background-color: $bg; border-bottom: 1px solid $line; }
    #infoIcon {
        background-color: $surface; border: 1px solid $line;
        border-radius: $radius_btn;
    }
    #statCap { color: $muted_fg; font-size: 11px; }
    #statVal { color: $text_bright; font-size: 13px; font-weight: 600; }
    #statSep { background-color: $line; }
    #seg {
        background-color: $muted; border: 1px solid $line;
        border-radius: $radius_btn;
    }
    #modeMarker { background: $ring; border-radius: 1px; }
    #seg QPushButton {
        background: transparent; color: $text_soft; border: 1px solid transparent;
        border-radius: $radius_btn; padding: 2px 12px; font-size: 12px;
        font-weight: 500; min-height: 18px;
    }
    #seg QPushButton:enabled:hover:!checked:!pressed { background-color: $tint; color: $text_bright; }
    #seg QPushButton:disabled { color: $text_muted; }
    #previewTools QPushButton[compact="true"] { padding: 0; text-align: center; }
    #previewTools QComboBox {
        background: $surface; color: $text; border: 1px solid $line;
        border-radius: $radius_btn; padding: 2px 22px 2px 9px; font-size: 12px;
        min-height: 22px; max-height: 28px;
    }
    #previewTools QComboBox:hover { background: $tint; border-color: $tint_line; color: $text_bright; }
    #previewTools QComboBox::drop-down { width: 20px; border: none; }
    #previewTools QComboBox::down-arrow { image: url("@chevron@"); width: 13px; height: 13px; }
    #previewTools QLineEdit {
        background: $btn; color: $text; border: 1px solid $input_border;
        border-radius: $radius_btn; padding: 2px 9px; font-size: 12px;
        min-height: 22px; max-height: 28px;
    }
    #previewTools QLineEdit:focus { border-color: $ring; }
    #typeChip { background: transparent; color: $text; border: 1px solid $line; border-radius: $radius_btn;
        font-size: 11px; padding: 2px 8px; text-align: left; min-height: 18px; }
    #typeChip:hover, #typeChip:checked { background: $tint; border-color: $tint_line; color: $text_bright; }
    #toolPanel { background: transparent; border: none; }
    #toolRow { background: transparent; color: $text; border: 1px solid transparent; border-radius: $radius_btn;
        padding: 5px 12px; text-align: left; font-size: 12px; }
    #toolRow:hover, #toolRow:checked { background: $tint; border-color: $tint_line; color: $text_bright; }
    #toolPanel QToolButton { background: $btn; color: $text; border: 1px solid transparent;
        border-radius: $radius_btn; font-size: 11px; padding: 4px 2px; }
    #toolPanel QToolButton:hover, #toolPanel QToolButton:checked { background: $tint;
        border-color: $tint_line; color: $text_bright; }
    #toolPanel QToolButton::menu-indicator { image: none; }
    #seg QPushButton:checked { background-color: $tint; border-color: $tint_line; color: $text_bright; font-weight: 600; }
    QComboBox {
        background: $btn; color: $text; border: 1px solid $line;
        border-radius: $radius_btn; padding: 2px 22px 2px 8px; font-size: 12px;
    }
    QComboBox:hover { background: $btn_hover; }
    QComboBox::drop-down { width: 22px; border: none; }
    QComboBox::down-arrow { image: url("@chevron@"); width: 14px; height: 14px; }
    QComboBox#archiveEncoding, QComboBox#viewMode {
        padding: 2px 22px 2px 10px; border-radius: $radius_btn;
    }
    QTreeWidget::item:selected, QListWidget::item:selected { background: $sel_tree; color: $sel_text; }
    #gallerySize { border-radius: $radius_btn; padding: 1px 3px 1px 6px; }
    #gallerySize::drop-down { width: 16px; }
    #gallerySize::down-arrow { width: 12px; height: 12px; }
    #zoomTools QPushButton { background: $btn; color: $text; border-radius: $radius_btn; padding: 1px 7px;
        border: 1px solid transparent; min-height: 20px; }
    #zoomTools QPushButton:hover { background: $tint; }
    #fontSample { border: 1px solid $line; border-radius: $radius_btn; padding: 9px 12px; background: $bg_alt; color: $text; }
    QSpinBox#freezeCount { min-width: 30px; background: $surface_alt; color: $text;
        border: 1px solid $input_border; border-radius: $radius_btn; }
    #rangeMinimum, #rangeMaximum, #databasePager, #splitSource, #outlineSearch, #keySearch {
        background: $btn; color: $text; border: 1px solid $line;
        border-radius: $radius_btn; padding: 3px 6px;
    }
    #outlineSearch, #keySearch { placeholder-text-color: $text_faint; }
    #outlineSearch:focus, #keySearch:focus { border-color: $ring; }
    #databasePager:focus { border-color: $ring; }
    #databasePager:disabled { color: $text_faint; }
    QSplitter#chartSplit::handle { background: $line; }
    QSplitter#chartSplit::handle:hover { background: $ring; }
    #splitSource:checked { background: $tint; border-color: $tint_line; }
    QProgressBar#dataProgress, QProgressBar#installProgress {
        background: $slider_groove; border: none; border-radius: 3px; }
    QProgressBar#installProgress::chunk { background: $ring; border-radius: 3px; }
    QProgressBar#dataProgress { background: $bg_alt; color: $text; text-align: center; min-height: 18px; font-size: 11px; }
    QProgressBar#dataProgress::chunk { background: $surface; border-bottom: 3px solid $ring; border-radius: 3px; }
    QTreeWidget#dataTree { alternate-background-color: $bg_alt; }
    #barBtn {
        background-color: $surface; color: $text_soft;
        border: 1px solid $line; border-radius: $radius_btn;
        font-size: 13px; padding: 0;
    }
    #barBtn[flat="true"] { background: transparent; border-color: transparent; }
    #barBtn:hover { background-color: $tint; border-color: $tint_line; }
    #barBtn:checked { background-color: $tint; border-color: $tint_line; color: $text_bright; }
    #barBtn:pressed, #seg QPushButton:pressed { background-color: $bg; color: $text; }

    #banner[kind="warn"] { background-color: $warn_bg; border-bottom: 1px solid $warn_border; }
    #banner[kind="info"] { background-color: $bg_alt; border-bottom: 1px solid $line; }
    #banner QLabel { color: $text; font-size: 12px; }
    #banner #bannerNote { background: $badge_bg; color: $badge_fg; border: 1px solid $badge_border;
        padding: 2px 6px; border-radius: $radius_btn; }
    #dismissInfo { background: transparent; border: 1px solid transparent; border-radius: $radius_btn; }
    #dismissInfo:hover { background: $tint; }
    #dismissInfo:focus { border-color: $ring; }

    #statusBar { background-color: $bg; border-top: 1px solid $line; }
    #statusBar QLabel { color: $muted_fg; font-size: 11px; }
    #statusBar QPushButton {
        background: $surface; color: $text; border: 1px solid $line; border-radius: $radius_btn;
        padding: 1px 8px; font-size: 11px;
    }
    #statusBar QPushButton:hover { background: $tint; }
    #statusSep { background-color: $line; }

    #inspector { background-color: $bg_alt; border: none;
                 border-left: 1px solid $line; }
    #inspector QCheckBox { spacing: 0; padding: 3px; border: 1px solid transparent; border-radius: $radius_btn; }
    #inspBody { background-color: $bg_alt; }
    QLabel#inspCount { color: $text; font-size: 12px; }
    #inspHead { border: 1px solid transparent; border-radius: $radius_btn;
        padding: 0 4px; text-align: left; background: transparent; }
    #distribution { background: transparent; color: $text_bright; font-size: 12px; font-weight: 600;
        border: none; text-align: left; padding: 3px 4px; min-height: 18px; }
    #logLevel { background: transparent; border: 1px solid $line; border-radius: $radius_btn;
        font-size: 11px; color: $text; padding: 0; min-height: 24px; }
    #logLevel:checked { background: $tint; border-color: $tint_line; color: $text_bright; font-weight: 600; }
    #inspTitle { color: $text_bright; font-size: 13px; font-weight: 600; }
    #inspTitle[nested="true"] { font-size: 12px; }
    #inspHead QLabel { background: transparent; border: none; }
    #inspectorDivider { background: $bg_alt; }
    #inspectorDivider:hover, #inspectorDivider:focus { background: $active; }
    #inspNote { color: $muted_fg; font-size: 12px; }
    #inspector #seg QPushButton { padding: 1px 2px; min-height: 20px; }
    #inspector #seg[measure="true"] QPushButton { padding: 1px 4px; min-width: 0; }
    #outlineFold { border: 1px solid transparent; border-radius: $radius_btn; background: transparent; }
    #outlineFold:hover { background: $tint; }
    #outlineFold:focus { border-color: $ring; }
    #ringAmount { font-size: 15px; font-weight: 600; }
    #inspKey { color: $text_faint; font-size: 12px; }
    #inspVal { color: $text_bright; font-size: 12px; font-weight: 500; }
    #inspBig { color: $text_bright; font-size: 20px; font-weight: 600; }
    #inspSub { color: $text_faint; font-size: 12px; }
    #inspRule { background-color: $line; }
    #inspCard {
        background-color: $card; border: 1px solid $card_border; border-radius: $radius_btn;
        color: $text_faint; font-size: 11px; padding: 8px 10px;
    }
    #inspField {
        background-color: $bg; border: 1px solid $line; border-radius: $radius_btn;
        color: $text; font-family: monospace; font-size: 11px;
        padding: 6px 8px;
    }
    #nodePath { background: $surface; border: 1px solid $line; border-radius: $radius_btn; }
    #nodePath QPushButton { background: transparent; color: $text_dim; border: none; padding: 3px 4px; font-size: 12px; }
    #nodePath QPushButton::menu-indicator { image: none; width: 0; }
    #nodePath QLabel { font-size: 11px; }
    #nodePath QLabel#nodeName { color: $text_bright; font-size: 12px; border: none;
        border-bottom: 2px solid $ring; padding: 0 2px; }
    #inspItem { background: transparent; border: 1px solid transparent; border-radius: $radius_btn; padding: 0; }
    #inspItem QLabel { background: transparent; }
    #inspBadge {
        background-color: $badge_bg; color: $badge_fg; border: 1px solid $badge_border; border-radius: $radius_btn;
        font-family: monospace; font-size: 10px; font-weight: 700;
    }
    #inspSym { color: $text; font-size: 12px; }
    #inspLine { color: $text_muted; font-size: 11px; }
    #inspCopy, #applyPermissions {
        background-color: $btn; border: 1px solid $line; border-radius: $radius_btn;
        color: $text_soft; padding: 0;
    }
    #applyPermissions { min-height: 26px; font-size: 12px; color: $text; }
    #inspAction, #addCue {
        border-width: 1px; border-style: solid; border-radius: $radius_btn;
        text-align: left; font-size: 12px; padding: 1px 7px; min-height: 20px;
    }
    #addCue { background: $surface_alt; color: $text; border: 1px solid $line; }
    #inspAction[popup="true"] {
        background-image: url("@drop@"); background-repeat: no-repeat;
        background-position: right center; background-origin: content;
    }
    #inspAction[primary="true"] { color: $text_bright; font-weight: 600; }
    #addCue:enabled:hover { background-color: $tint; border-color: $tint_line; }
    #addCue:pressed { background-color: $surface; }
    #inspAction[emphasis="true"] { color: $ring; border-color: $ring; text-align: center; }
    #inspCopy { background: transparent; border-color: transparent; }
    #applyPermissions:enabled { background: $sel_tree; color: $sel_text; }
    #inspAction:disabled, #addCue:disabled, #applyPermissions:disabled { background: $surface; color: $text_faint; }
    #seg QPushButton:focus, #barBtn:focus, #applyPermissions:focus, #inspAction:focus, #addCue:focus, #inspCopy:focus,
    #typeChip:focus, #toolRow:focus, #logLevel:focus, #zoomTools QPushButton:focus, #inspector QCheckBox:focus,
    #splitSource:focus, #rangeMinimum:focus, #rangeMaximum:focus, #statusBar QPushButton:focus,
    QComboBox:focus, #fontSample:focus, QSpinBox#freezeCount:focus { border-color: $ring; }
    #inspAction[variant="default"]:focus { border-color: $on_active; }
""".replace("@chevron@", str(ICONS / "chevron-down.svg"))
   .replace("@drop@", str(ICONS.parent / "qtshadcn/chevron-down.svg")))


class ThemedDialog(QDialog):
    margin = 18
    STYLE = Template("""
        QDialog { background: $bg; color: $text; }
        QLineEdit { background: $surface_alt; color: $text; border: 1px solid $input_border;
            border-radius: $radius_btn; padding: 4px 7px;
            selection-background-color: $sel_tree; selection-color: $sel_text; }
        QLineEdit:focus { border-color: $ring; }
        QComboBox QLineEdit, QSpinBox QLineEdit { padding: 0; border: none; }
    """)

    def __init__(self, parent, title, panel=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.apply_theme(parent.theme if panel is None else panel)

    def apply_theme(self, panel):
        from qv.desktop import settings_ui

        self.setStyleSheet(settings_ui.STYLE.substitute(panel, icons=ICONS.as_posix())
                           + self.STYLE.substitute(panel) + palette.SCROLLBARS.substitute(panel)
                           + checkbox_style(panel))

    def event(self, event):
        if event.type() == QEvent.Polish:
            if layout := self.layout():
                layout.setContentsMargins(self.margin, self.margin, self.margin, self.margin)
                layout.setSpacing(12)
            variants = {QDialogButtonBox.AcceptRole: "default", QDialogButtonBox.ActionRole: "ghost",
                        QDialogButtonBox.DestructiveRole: "destructive"}
            for box in self.findChildren(QDialogButtonBox):
                for button in box.buttons():
                    if not button.property("variant"):
                        button.setProperty("variant", variants.get(box.buttonRole(button), "outline"))
        return super().event(event)


SECTION_PAGE_STYLE = Template("""
    QPushButton { background: $surface; color: $text; border: 1px solid $line;
        border-radius: $radius_btn; padding: 5px 10px; }
    QPushButton:hover { background: $tint; border-color: $tint_line; }
    QPushButton:focus { border-color: $ring; }
    QPushButton:disabled { color: $text_muted; }
    QLineEdit, QFrame#choicePopup { background: $surface_alt; color: $text;
        border: 1px solid $input_border; border-radius: $radius_btn; }
    QLineEdit { padding: 6px 9px; placeholder-text-color: $text_muted; }
    QLineEdit:focus { border-color: $ring; }
    QTreeWidget, QListView { background: $bg; color: $text; border: none; }
    QTreeWidget::item, QListView::item { padding: 6px 8px; }
    QTreeWidget::item:hover, QListView::item:hover { background: $tree_hover; }
    QTreeWidget::item:selected, QListView::item:selected { background: $sel_tree; color: $sel_text; }
    QHeaderView::section { background: $surface; color: $text_faint;
        padding: 6px; border: none; border-bottom: 1px solid $line; }
    QSplitter::handle { background: $line; }
""")


class SectionTabs(QTabWidget):
    """Keep native tabs and expose a direct jump when the strip overflows."""

    def __init__(self, colours, *, overflow_only=False):
        super().__init__()
        self.overflow_only = overflow_only
        self.overflow = set()
        self.tabBar().setExpanding(False)
        if overflow_only:
            self.setUsesScrollButtons(False)
            self.setElideMode(Qt.ElideRight)
            self.currentChanged.connect(self.fit_tabs)
        self.setAttribute(Qt.WA_StyledBackground)
        set_theme_style(self, Template("QTabWidget { background: $surface; }"
                                       "QTabWidget::pane { border: none; border-top: 1px solid $line; }"
                                       + (SECTION_PAGE_STYLE.template if overflow_only else "")), colours)
        set_theme_style(self.tabBar(), Template("""
            QTabBar::tab { background: transparent; padding: 8px 7px 7px;
                margin: 0 3px; border: none; border-bottom: 2px solid transparent; color: $text_faint; }
            QTabBar::tab:hover { color: $text; border-bottom-color: $tint_line; }
            QTabBar::tab:selected { color: $text_bright; border-bottom-color: $ring; }
            QTabBar::tab:focus { background: $tree_hover; }
            QTabBar::tab:disabled { color: $text_muted; }
            QToolButton { background: $surface; color: $text; border: none; }
            QToolButton:hover { background: $btn_hover; }
        """), colours)
        self.tabBar().installEventFilter(self)
        self.picker = QToolButton(objectName="tabPicker")
        label = "More Tabs" if overflow_only else "All Tabs"
        self.picker.setAccessibleName(label)
        self.picker.setToolTip(label)
        self.picker.setFocusPolicy(Qt.StrongFocus)
        self.refresh_icon(colours)
        self.picker.setPopupMode(QToolButton.InstantPopup)
        set_theme_style(self.picker, Template("""
            #tabPicker { background: $surface; padding: 4px; border-radius: $radius_btn; }
            #tabPicker:hover, #tabPicker:focus { background: $tint; }
            #tabPicker::menu-indicator { image: none; }
        """), colours)
        menu = QMenu(self.picker)
        menu.aboutToShow.connect(self.populate)
        self.picker.setMenu(menu)
        self.setCornerWidget(self.picker)
        self.picker.hide()

    def refresh_icon(self, colours):
        self.picker.setIcon(control_icon("ellipsis", colours["text"]))

    def fit_tabs(self):
        bar = self.tabBar()
        if not self.overflow_only:
            self.picker.setVisible(self.count() > 1 and bar.sizeHint().width() > self.width())
            return
        widths = {i: bar.tabSizeHint(i).width() for i in range(self.count())
                  if self.isTabVisible(i) or i in self.overflow}
        hidden = set()
        if sum(widths.values()) > self.width():
            room = self.width() - self.picker.sizeHint().width() - 6
            room -= widths.pop(self.currentIndex(), 0)
            for i, width in widths.items():
                room -= width
                if room < 0:
                    hidden.add(i)
        for i in self.overflow - hidden:
            bar.setTabVisible(i, True)
        for i in hidden - self.overflow:
            bar.setTabVisible(i, False)
        self.overflow = hidden
        self.picker.setVisible(bool(hidden))

    def available(self):
        return [i for i in range(self.count()) if self.isTabEnabled(i)
                and (self.isTabVisible(i) or i in self.overflow)]

    def populate(self):
        menu = self.picker.menu()
        menu.clear()
        for index in self.available():
            if self.overflow_only and index not in self.overflow:
                continue
            action = menu.addAction(self.tabText(index))
            if not self.overflow_only:
                action.setCheckable(True)
                action.setChecked(index == self.currentIndex())
            action.triggered.connect(lambda _, i=index: self.setCurrentIndex(i))

    def eventFilter(self, obj, event):
        if (obj is self.tabBar() and event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress)
                and event.key() in (Qt.Key_Home, Qt.Key_End, Qt.Key_Left, Qt.Key_Right)):
            if event.type() == QEvent.ShortcutOverride:
                event.accept()
                return True
            if self.overflow_only and event.key() in (Qt.Key_Left, Qt.Key_Right):
                indices = self.available()
                if self.currentIndex() in indices:
                    step = 1 if event.key() == Qt.Key_Right else -1
                    self.setCurrentIndex(indices[(indices.index(self.currentIndex()) + step) % len(indices)])
                    return True
            if event.key() in (Qt.Key_Home, Qt.Key_End) and (indices := self.available()):
                self.setCurrentIndex(indices[0 if event.key() == Qt.Key_Home else -1])
                return True
        return super().eventFilter(obj, event)

    def event(self, event):
        if event.type() in (QEvent.Show, QEvent.Resize, QEvent.LayoutRequest) and hasattr(self, "picker"):
            self.fit_tabs()
        return super().event(event)


PreviewTabs = SectionTabs


MODE_ICONS = {
    "Grid": "blocks", "List": "menu", "Tree": "list-tree", "Sunburst": "chart-pie", "Filmstrip": "film",
    "Treemap": "app-window", "Image": "image", "Source": "code-xml", "Layers": "layers",
    "Histogram": "chart-no-axes-column-decreasing", "EXIF": "camera", "Channels": "palette",
    "Environment": "list-tree",
    "Pages": "files", "Text": "file-text", "Details": "info", "OCR": "scan-search", "Table": "blocks",
    "Chart": "chart-no-axes-column-decreasing", "Play": "play", "Streams": "layers", "Storyboard": "film",
    "Spectrogram": "activity", "Formatted": "eye", "Structure": "list-tree", "Changes": "git-branch",
    "Headers": "menu", "Attachments": "package", "Message": "file-text", "Outline": "list-tree",
    "Graph": "git-merge", "Slides": "app-window", "Notes": "pencil", "Hex": "hash", "Split": "flip-horizontal",
    "Slider": "arrow-right-left", "Overlay": "layers", "Difference": "replace",
    "Overview": "info", "Flat List": "menu", "Canvas": "app-window",
}


class ModeTab(QPushButton):
    """A view tab, showing its icon and name.

    text() stays the view's name, which is what switching goes by."""

    def __init__(self, name, colour):
        super().__init__(name)
        self.setToolTip(name)
        self.setAccessibleName(name)
        if name in MODE_ICONS:
            self.setIcon(control_icon(MODE_ICONS[name], colour))

    def sizeHint(self):
        hint = super().sizeHint()
        if not self.icon().isNull():  # room for the gap beside the icon
            hint.setWidth(hint.width() + 6)
        return hint

    def minimumSizeHint(self):
        return self.sizeHint()


class Segmented(QFrame):
    """Show exclusive view buttons, or the same choices in a compact menu."""

    def __init__(self, buttons, activate):
        super().__init__()
        self._row = QFrame()
        self._row.setObjectName("seg")
        lay = QHBoxLayout(self._row)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        group = QButtonGroup(self)
        for btn in buttons:
            btn.setCheckable(True)
            group.addButton(btn)
            lay.addWidget(btn)
        group.buttonClicked.connect(lambda button: activate(button.text()))

        self.picker = QComboBox()
        self.picker.setObjectName("viewMode")
        self.picker.setAccessibleName("View")
        self.picker.textActivated.connect(activate)
        self.setAccessibleName("Preview Mode")
        self.setMinimumWidth(100)
        stack = QStackedLayout(self)
        stack.addWidget(self._row)
        stack.addWidget(self.picker)
        self.slide = None

    def indicate(self, previous, target, duration):
        if not duration or not previous or previous is target or not (previous.isVisible() and target.isVisible()):
            return
        if self.slide is None:
            marker = QFrame(self._row, objectName="modeMarker")
            marker.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.slide = QPropertyAnimation(marker, b"geometry", self)
            self.slide.setEasingCurve(QEasingCurve.OutCubic)
            self.slide.finished.connect(marker.hide)

        def underline(button):
            bounds = button.geometry()
            return QRect(bounds.x() + 8, bounds.bottom() - 1, bounds.width() - 16, 2)

        marker = self.slide.targetObject()
        self.slide.stop()
        self.slide.setDuration(duration)
        self.slide.setStartValue(marker.geometry() if marker.isVisible() else underline(previous))
        self.slide.setEndValue(underline(target))
        marker.show()
        self.slide.start()

    def relayout(self):
        self._row.layout().invalidate()
        self._row.layout().activate()
        self.updateGeometry()

    def fit(self):
        self.layout().setCurrentWidget(
            self.picker if self.width() < self._row.sizeHint().width() else self._row)

    def resizeEvent(self, event):
        self.fit()
        super().resizeEvent(event)

    def event(self, event):
        if event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress) and event.key() in (Qt.Key_Home, Qt.Key_End):
            event.accept()
            if event.type() == QEvent.KeyPress:
                buttons = [b for b in self._row.findChildren(QPushButton) if b.isEnabled() and not b.isHidden()]
                if buttons:
                    button = buttons[0 if event.key() == Qt.Key_Home else -1]
                    button.setFocus(Qt.TabFocusReason)
                    if not button.isChecked():
                        button.click()
            return True
        if (event.type() == QEvent.ShortcutOverride and self.picker.hasFocus()
                and self.window().testAttribute(Qt.WA_KeyboardFocusChange)):
            if event.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
                event.accept()
                return True
        return super().event(event)


# Sidebar actions that work on what is shown, so they sit on it instead.
PREVIEW_ACTIONS = frozenset({
    "Format Code", "Compare Formatting", "Next Function", "Previous Change", "Next Change",
    "Next Exception", "Next Paragraph", "Next Code Block", "Previous Key", "Next Key",
    "Edit Inline", "Edit Image", "Copy Image", "Copy Contents",
})


RUNS = ("Run Script", "Run Program")


class PreviewTools(QWidget):
    """The preview's buttons, a group in the header beside the view switch.

    Placed by hand: what does not fit moves into the panel below, which the buttons share."""

    GAP, PAD, HIGH = 6, 0, 30

    def __init__(self, theme, labels="icons", host=None, duration=0):
        super().__init__(host)
        self.colours, self.labels = theme, labels
        self.duration, self.host = duration, host
        self.opened = None  # the button whose panel a click opened
        self.pill = QFrame(self, objectName="previewTools")
        self.pill.installEventFilter(self)
        self.stash = QWidget(self)  # buttons waiting in the menu
        self.stash.hide()
        self.more = Button(variant="ghost", size="sm", icon="ellipsis", colours=theme,
                           object_name="barBtn", tooltip="More Buttons")
        self.more.setParent(self.pill)
        self.more.setFixedSize(30, 28)
        self.more.clicked.connect(self.show_panel)
        self.more.hide()
        self.panel = None
        self.items = []
        self.actions_by_label = {}
        self.presenting = False
        self._arranging = False
        set_theme_style(self.pill, Template(
            "#previewTools { border: none; background: transparent; border-radius: $radius_btn; }"), theme)
        self.more.installEventFilter(self)
        self.hide()

    def add(self, widget, first=False):
        self._move(widget, self.pill)
        self.items.insert(0 if first else len(self.items), widget)
        widget.installEventFilter(self)
        self.sync()

    def action(self, label, callback, icon=None):
        self.drop(label)
        same = next((w for w in self.items if isinstance(w, QPushButton) and w.text() == label), None)
        if same is not None:  # the preview already has its own
            return same
        button = action_ui.button(label, self.colours, icon)
        button.clicked.connect(callback)
        self.actions_by_label[label] = button
        self.add(button)
        return button

    def drop(self, *labels):
        for label in labels or tuple(self.actions_by_label):
            button = self.actions_by_label.pop(label, None)
            if button is not None:
                self.items.remove(button)
                button.hide()
                button.deleteLater()
        self.sync()

    def sync(self):
        shown = not self.presenting and any(not w.isHidden() for w in self.items)
        self.setVisible(shown)
        if not shown:
            self.close_panel()
        self.updateGeometry()
        if shown:
            self.arrange()

    def _move(self, widget, parent):
        if widget.parentWidget() is parent:
            return
        hidden = widget.testAttribute(Qt.WA_WState_ExplicitShowHide) and widget.isHidden()
        widget.setParent(parent)
        widget.setVisible(not hidden)

    def _look(self, button):
        """The icon and words a button is painted with; its text() is left alone."""
        name = button.text().replace("&&", "&").strip()
        icon = button.icon()
        if icon.isNull() and (name in action_ui.ICONS or name.partition(" ")[0] in action_ui.PREFIXES):
            icon = control_icon(action_ui.symbol(name), self.colours["text"])
        if name in RUNS:  # it runs code, so it always says so
            return icon, name
        if icon.isNull():
            return icon, name
        if self.labels == "icons":
            return icon, ""
        name = name or button.accessibleName()
        return (QIcon(), name) if self.labels == "text" and name else (icon, name)

    def _size(self, widget):
        hint = widget.sizeHint()
        width = max(min(hint.width(), widget.maximumWidth()), widget.minimumWidth())
        height = max(min(hint.height(), widget.maximumHeight()), widget.minimumHeight())
        if isinstance(widget, QPushButton):
            icon, text = self._look(widget)
            if not text:
                width = 30
            else:
                width = widget.fontMetrics().horizontalAdvance(text) + 26
                width += (0 if icon.isNull() else widget.iconSize().width() + 6) + (14 if widget.menu() else 0)
            height = 28
        else:
            height = 28
        return width, height

    def _shown(self):
        return [w for w in self.items if not w.isHidden()]

    def _span(self, widgets):
        return sum(self._size(w)[0] for w in widgets) + self.GAP * max(0, len(widgets) - 1)

    def sizeHint(self):
        return QSize(self._span(self._shown()) + 2 * self.PAD, self.HIGH)

    def minimumSizeHint(self):
        if not self.items:
            return QSize(0, self.HIGH)
        kept = [w for w in self._shown() if not isinstance(w, QPushButton) or w.text() in RUNS]
        width = 30 + (self.GAP + self._span(kept) if kept else 0)
        return QSize(min(width + 2 * self.PAD, self.sizeHint().width()), self.HIGH)

    def fill_panel(self):
        """The buttons there was no room for, as tiles."""
        content = QWidget(self)
        content.hide()
        grid = QGridLayout(content)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        waiting = [w for w in self._shown() if w.parentWidget() is self.stash]
        for index, widget in enumerate(waiting):
            name = self._name(widget)
            icon = widget.icon()
            if icon.isNull():
                icon = control_icon(action_ui.symbol(name), self.colours["text"])
            tile = QToolButton(content, text=name, toolTip=widget.toolTip() or name)
            tile.setIcon(icon)
            tile.setIconSize(QSize(18, 18))
            tile.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            tile.setFixedSize(92, 64)
            tile.setAccessibleName(name)
            if tile.fontMetrics().horizontalAdvance(name) > 82:
                tile.setText(name.replace(" ", "\n", 1))
            tile.setEnabled(widget.isEnabled())
            tile.setCheckable(widget.isCheckable())
            tile.setChecked(widget.isChecked())
            if widget.menu():
                tile.setMenu(widget.menu())
                tile.setPopupMode(QToolButton.InstantPopup)
            else:
                tile.clicked.connect(widget.click)
                tile.clicked.connect(self.close_panel)
            grid.addWidget(tile, index // 3, index % 3)
        return content

    def _menu_rows(self, menu):
        content = QWidget(self)
        content.hide()
        rows = QVBoxLayout(content)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(2)
        menu.aboutToShow.emit()  # some menus fill themselves only now
        for action in menu.actions():
            if action.isSeparator() or not action.isVisible():
                continue
            row = Button(action.text().replace("&&", "&"), variant="ghost", size="sm",
                         icon=action.icon(), object_name="toolRow", colours=self.colours)
            row.setEnabled(action.isEnabled())
            row.setCheckable(action.isCheckable())
            row.setChecked(action.isChecked())
            row.clicked.connect(self.close_panel)
            row.clicked.connect(lambda _=False, a=action: a.trigger())
            rows.addWidget(row)
        return content

    @staticmethod
    def _name(widget):
        return widget.text().replace("&&", "&").strip() or widget.accessibleName()

    def _pour(self, content, button):
        if self.panel is None:
            self.panel = ToolPanel(self.host, self.colours)
            self.panel.installEventFilter(self)
        self.panel.pour(content, button, self.mapTo(self.host, self.rect().bottomLeft()).y(), self.duration)

    def open_panel(self, button, content):
        self._pour(content, button)
        if self.opened is None:
            QApplication.instance().installEventFilter(self)
        self.opened = button
        self.panel.setFocus()

    def close_panel(self):
        if self.opened is not None:
            QApplication.instance().removeEventFilter(self)
            self.opened = None
        if self.panel is not None:
            self.panel.drain(self.duration)

    def show_panel(self):
        if self.opened is self.more:
            self.close_panel()
        else:
            self.open_panel(self.more, self.fill_panel())

    def _point_at(self, button):
        """Name the icon under the pointer, unless a click holds the panel open."""
        if self.opened is not None or not button.isEnabled():
            return
        if self._look(button)[1] if button is not self.more else False:
            self.close_panel()
        else:
            name = self._name(button)
            if name:
                self._pour(QLabel(name, objectName="inspVal"), button)

    def event(self, event):
        if event.type() == QEvent.Leave and self.opened is None:
            self.close_panel()
        return super().event(event)

    def arrange(self):
        if self._arranging or self.width() <= 0:
            return
        self._arranging = True
        try:
            shown = self._shown()
            for widget in shown:
                if isinstance(widget, QPushButton):
                    # Its width follows what it shows here, not what its owner fixed it to.
                    if widget.minimumWidth() or widget.maximumWidth() < QWIDGETSIZE_MAX:
                        widget.setMinimumWidth(0)
                        widget.setMaximumWidth(QWIDGETSIZE_MAX)
                    compact = not self._look(widget)[1]
                    if widget.property("compact") != compact:
                        widget.setProperty("compact", compact)
                        widget.style().unpolish(widget)
                        widget.style().polish(widget)
                    widget.update()
            self._line(shown)
        finally:
            self._arranging = False

    def _line(self, shown):
        room = self.width() - 2 * self.PAD
        placed = list(shown)
        if self._span(placed) > room:
            room -= 30 + self.GAP
            # From the end; page pickers cannot live in a menu, and Run Script stays in sight.
            for widget in reversed(shown):
                if self._span(placed) <= room:
                    break
                if isinstance(widget, QPushButton) and widget.text() not in RUNS:
                    placed.remove(widget)
            if self._span(placed) > room:  # not even these: the menu names them
                placed = [w for w in placed if not isinstance(w, QPushButton)]
        for widget in shown:
            self._move(widget, self.pill if widget in placed else self.stash)
        x = self.PAD
        for widget in placed:
            width, height = self._size(widget)
            widget.setGeometry(x, (self.HIGH - height) // 2, width, height)
            x += width + self.GAP
        self.more.setVisible(len(placed) < len(shown))
        self.more.move(x, (self.HIGH - 28) // 2)
        self.pill.setGeometry(0, 0, self.width(), self.HIGH)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def showEvent(self, event):
        super().showEvent(event)
        self.arrange()

    def eventFilter(self, widget, event):
        kind = event.type()
        if self.opened is not None and self._dismisses(widget, event):
            return True
        if widget is self.pill:
            if kind == QEvent.LayoutRequest:
                self.arrange()
        elif widget is self.more or widget in self.items:
            if kind in (QEvent.ShowToParent, QEvent.HideToParent):
                if not self._arranging:
                    self.sync()
            elif kind == QEvent.Enter and isinstance(widget, QPushButton):
                self._point_at(widget)
            elif kind == QEvent.ToolTip and isinstance(widget, QPushButton) and not self._look(widget)[1]:
                return True  # the panel already names it
            elif (kind == QEvent.MouseButtonPress and isinstance(widget, QPushButton)
                    and widget.menu() and event.button() == Qt.LeftButton and widget.isEnabled()):
                if self.opened is widget:
                    self.close_panel()
                else:
                    self.open_panel(widget, self._menu_rows(widget.menu()))
                return True
            elif kind == QEvent.Paint and isinstance(widget, QPushButton) and widget is not self.more:
                option = QStyleOptionButton()
                widget.initStyleOption(option)
                option.icon, option.text = self._look(widget)
                option.text = option.text.replace("&", "&&")
                QStylePainter(widget).drawControl(QStyle.CE_PushButton, option)
                return True
        return False

    def _dismisses(self, widget, event):
        """Escape or a press elsewhere closes a clicked-open panel; True if that used the key."""
        kind = event.type()
        if kind in (QEvent.ShortcutOverride, QEvent.KeyPress) and event.key() == Qt.Key_Escape:
            event.accept()
            if kind == QEvent.KeyPress:
                self.close_panel()
            return True
        if kind == QEvent.MouseButtonPress and isinstance(widget, QWidget):
            inside = any(w is widget or w.isAncestorOf(widget) for w in (self, self.panel))
            if not inside:
                self.close_panel()
        return False


class InfoBar(QFrame):
    """The stats strip: an icon, a row of captioned numbers, then controls."""

    def __init__(self, icon_name: str):
        super().__init__()
        self.theme = palette.QUICKLOOK
        self.setObjectName("infoBar")
        self.metadata = "classic"
        self.setFixedHeight(52)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(0)
        icon = QLabel()
        icon.setObjectName("infoIcon")
        icon.setFixedSize(30, 30)
        icon.setAlignment(Qt.AlignCenter)
        themed = icon_name if isinstance(icon_name, QIcon) else QIcon.fromTheme(icon_name)
        if themed.isNull():
            themed = QIcon.fromTheme("text-x-generic")
        icon.setPixmap(themed.pixmap(18, 18))
        lay.addWidget(icon, 0, Qt.AlignVCenter)
        lay.addSpacing(14)
        self._cells = QHBoxLayout()
        self._cells.setSpacing(12)
        self._stats = []
        self.selector = None
        self.tools = None  # where buttons go, when the preview has its own row
        self._icon = icon
        lay.addLayout(self._cells)
        lay.addStretch(1)
        self._controls = QHBoxLayout()
        self._controls.setSpacing(8)
        lay.addLayout(self._controls)

    def configure(self, prefs, colours):
        self.theme = colours
        self.metadata = prefs.get("metadata", "classic")
        self._icon.setVisible(prefs.get("show_icons") != "off")
        accent = prefs.get("format_accents") == "on"
        set_theme_style(self._icon, Template("border: 1px solid $accent;" if accent else ""), colours)
        self.setFixedHeight({"compact": 42, "spacious": 64}.get(prefs.get("density"), 52))

    def set_stats(self, stats):
        """stats: [(caption, value)] or [(caption, value, colour)]."""
        while self._cells.count():
            item = self._cells.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._stats.clear()
        captions = []
        for i, stat in enumerate(s for s in stats if s and s[1] not in (None, "")):
            captions.append(f"{stat[0]}  {stat[1]}")
            if self.metadata == "hidden":
                continue
            if self.metadata == "badges":
                badge = Badge(captions[-1], object_name="statBadge")
                self._cells.addWidget(badge, 0, Qt.AlignVCenter)
                self._stats.append((badge, None))
                continue
            sep = None
            if i:
                sep = QFrame()
                sep.setObjectName("statSep")
                sep.setFixedSize(1, 26)
                self._cells.addWidget(sep, 0, Qt.AlignVCenter)
            cell = QVBoxLayout()
            cell.setContentsMargins(0, 0, 0, 0)
            cell.setSpacing(1)
            cap = QLabel(stat[0])
            cap.setObjectName("statCap")
            cap.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            val = QLabel(str(stat[1]))
            val.setObjectName("statVal")
            val.setTextFormat(Qt.PlainText)
            val.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            if len(stat) > 2 and stat[2]:
                _value_ink(val, stat[2], self.theme)
            cell.addWidget(cap)
            cell.addWidget(val)
            holder = QWidget()
            holder.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            holder.setLayout(cell)
            self._cells.addWidget(holder, 0, Qt.AlignVCenter)
            self._stats.append((holder, sep))
        self.setAccessibleDescription(" · ".join(captions))
        self._icon.setToolTip("\n".join(captions))
        self._fit_stats()

    def _fit_stats(self):
        # Reserve controls at their natural widths, then fit whole cells.
        # All values remain available via the file icon on a narrow screen.
        tools = self.tools if self.tools is not None and self.tools.parentWidget() is self else None
        remaining = (self.contentsRect().width() - self.layout().contentsMargins().left() * 2
                     - self._icon.width() - 14 - self._controls.sizeHint().width() - 12)
        if tools is not None and not tools.isHidden():
            # The controls' hint counts the buttons only up to the cap set below.
            capped = min(tools.sizeHint().width(), tools.maximumWidth())
            remaining += capped - tools.minimumSizeHint().width()
        selector = self.selector
        if selector and not selector.isHidden():
            remaining += min(selector.maximumWidth(), selector.sizeHint().width())
            width = selector._row.sizeHint().width()
            # Long mode lists should still leave room for the first two file details.
            reserve = sum(cell.sizeHint().width() + 12 for cell, _ in self._stats[:2]) if selector.picker.count() > 6 else 0
            if width + reserve > remaining:
                width = max(110, selector.picker.sizeHint().width() + 10)
            if selector.maximumWidth() != width:
                selector.setMaximumWidth(width)
            remaining -= width
        for holder, separator in self._stats:
            remaining -= holder.sizeHint().width() + (25 if separator else 0)
            holder.setVisible(remaining >= 0)
            if separator:
                separator.setVisible(remaining >= 0)
        if tools is not None:
            spare = max(0, remaining)  # a hidden stat leaves this negative
            width = tools.minimumSizeHint().width() + spare
            if tools.maximumWidth() != width:
                tools.setMaximumWidth(width)

    def event(self, event):
        if event.type() in (QEvent.Resize, QEvent.LayoutRequest, QEvent.Show) and hasattr(self, "_controls"):
            self._fit_stats()
        return super().event(event)

    def add_control(self, widget):
        if isinstance(widget, Segmented):
            self.selector = widget
        elif self.tools is not None:
            self.tools.add(widget)
            return
        self._controls.addWidget(widget, 0, Qt.AlignVCenter)

    def add_button(self, text: str, tip: str, checkable: bool = False,
                   first: bool = False):
        btn = QPushButton(text)
        btn.setObjectName("barBtn")
        btn.setFlat(not text)
        btn.setAccessibleName(tip)
        btn.setToolTip(tip)
        btn.setFixedSize(30, 26)
        btn.setCheckable(checkable)
        if first and self.tools is not None:
            self.tools.add(btn, first=True)
        elif first:
            self._controls.insertWidget(0, btn, 0, Qt.AlignVCenter)
        else:
            self.add_control(btn)
        return btn


class Banner(QFrame):
    """One line across the top of a view: a warning, or a note."""

    def __init__(self, theme):
        super().__init__()
        self.theme = theme
        self.setObjectName("banner")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 7, 14, 7)
        self._icon = QLabel()
        self._text = QLabel()
        self._text.setTextFormat(Qt.PlainText)
        self._text.setWordWrap(True)
        self._note = Badge("", object_name="bannerNote")
        lay.addWidget(self._icon)
        lay.addSpacing(6)
        lay.addWidget(self._text, 1)
        lay.addWidget(self._note)
        self.dismiss = Button(variant="ghost", size="xs", icon="x", colours=theme,
                              object_name="dismissInfo", tooltip="Dismiss Notice")
        self.dismiss.set_theme_icon("x", theme, "muted_fg")
        self.dismiss.setFixedSize(24, 24)
        self.dismiss.clicked.connect(self.hide)
        lay.addWidget(self.dismiss)
        self.hide()

    def show_message(self, text: str, kind: str = "info", note: str = ""):
        self.setProperty("kind", kind)
        self.style().unpolish(self)
        self.style().polish(self)
        self.refresh_icon(self.theme)
        self.dismiss.setVisible(kind == "info")
        self.setAccessibleName(" · ".join(filter(None, (text, note))))
        self._text.setText(text)
        self._note.setText(note)
        self._note.setVisible(bool(note))
        self.show()

    def refresh_icon(self, colours):
        self.theme = colours
        name, ink = ("circle-alert", "warn") if self.property("kind") == "warn" else ("info", "muted_fg")
        self._icon.setPixmap(control_icon(name, colours[ink]).pixmap(16, 16))


class StatusBar(QFrame):
    """The bottom line: counts on the left, totals on the right."""

    HEIGHT = 28

    def __init__(self):
        super().__init__()
        self.setObjectName("statusBar")
        self.setFixedHeight(self.HEIGHT)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 0, 14, 0)
        row.setSpacing(10)
        self._lay = QHBoxLayout()
        self._lay.setSpacing(10)
        self._lay.addStretch(1)
        row.addLayout(self._lay, 1)

    def set_parts(self, left=(), right=()):
        while self._lay.count():
            item = self._lay.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

        self.parts = []
        self.setToolTip("  ·  ".join(str(p) for p in (*left, *right) if p))

        def add(parts):
            for i, part in enumerate(p for p in parts if p):
                sep = None
                if i:
                    sep = QFrame()
                    sep.setObjectName("statusSep")
                    sep.setFixedSize(1, 12)
                    self._lay.addWidget(sep, 0, Qt.AlignVCenter)
                label = QLabel(part)
                label.setTextFormat(Qt.RichText)
                label.setMinimumWidth(0)
                label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                label.setMaximumWidth(label.sizeHint().width() + 2)
                self._lay.addWidget(label, label.maximumWidth())
                self.parts.append((label, sep))

        add(left)
        self._lay.addStretch(1)
        add(right)
        self._fit()
        self.setVisible(bool(left or right))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        if not getattr(self, "parts", None):
            return
        remaining = self.width() - 42
        for i in dict.fromkeys((0, len(self.parts) - 1, *range(len(self.parts)))):
            label, sep = self.parts[i]
            cost = label.maximumWidth() + (21 if sep else 10)
            visible = remaining >= cost
            label.setVisible(visible)
            if sep:
                sep.setVisible(visible)
            if visible:
                remaining -= cost
        for (previous, _), (label, sep) in zip(self.parts, self.parts[1:]):
            if sep:
                sep.setVisible(not previous.isHidden() and not label.isHidden())


class Ring(QLabel):
    """A compact proportion chart with the same values available as text."""

    def __init__(self, parts, caption, size):
        super().__init__(caption)
        self.parts = parts
        self.active = None
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        self.setObjectName("inspVal")

    def paintEvent(self, event):
        from PySide6.QtGui import QPen

        super().paintEvent(event)
        width = self.width() // 8
        rect = QRectF(self.rect()).adjusted(width, width, -width, -width)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            angle = 90 * 16
            for i, (fraction, colour) in enumerate(self.parts):
                painter.setOpacity(1 if self.active in (None, i) else 0.3)
                span = round(360 * 16 * fraction)
                painter.setPen(QPen(QColor(colour), width, Qt.SolidLine, Qt.FlatCap))
                gap = min(span // 5, 30) if len(self.parts) > 1 else 0
                painter.drawArc(rect, angle - gap // 2, gap - span)
                angle -= span


class Bar(QWidget):
    """A thin horizontal meter, for counts in a list."""

    def __init__(self, fraction: float, colour: str, track: str, height: int = 4):
        super().__init__()
        self._f = max(0.0, min(float(fraction), 1.0))
        self._colour = QColor(colour)
        self._track = QColor(track)
        self.setFixedHeight(height + 4)
        self.setMinimumWidth(40)
        self._h = height

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        y = (self.height() - self._h) / 2
        r = self._h / 2
        p.setBrush(self._track)
        p.drawRoundedRect(QRectF(0, y, self.width(), self._h), r, r)
        if self._f > 0:
            p.setBrush(self._colour)
            w = max(self.width() * self._f, self._h)
            p.drawRoundedRect(QRectF(0, y, w, self._h), r, r)
        p.end()


class StackBar(QWidget):
    """Proportions of a whole, side by side in one rounded bar."""

    highlighted = Signal()

    def __init__(self, parts, track: str):
        super().__init__()
        self._parts = [(max(float(v), 0.0), QColor(c)) for v, c in parts]
        self._track = QColor(track)
        self.total = sum(v for v, _ in self._parts)
        self.legend = []
        self.active = None
        self.setFixedHeight(12)  # Keep the hit area larger than the painted strip.

    def highlight(self, active):
        if active == self.active:
            return
        self.active = active
        for i, (row, *_) in enumerate(self.legend):
            row.setProperty("highlight", i == active)
            row.update()
        self.highlighted.emit()
        self.update()

    def eventFilter(self, button, event):
        if isinstance(button, QPushButton) and event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress):
            key = event.key()
            if key in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
                if event.type() == QEvent.ShortcutOverride:
                    event.accept()
                    return True
                if key != Qt.Key_Space:
                    button.click()
                    return True
        if event.type() in (QEvent.Enter, QEvent.FocusIn):
            self.highlight(next(i for i, row in enumerate(self.legend) if row[0] is button))
        elif event.type() in (QEvent.Leave, QEvent.FocusOut):
            self.highlight(None)
        return False

    def mouseMoveEvent(self, event):
        offset = event.position().x() * self.total / self.width()
        for i, (amount, _) in enumerate(self._parts):
            offset -= amount
            if offset < 0:
                self.highlight(i)
                return
        self.highlight(None)

    def leaveEvent(self, event):
        self.highlight(None)

    def mousePressEvent(self, event):
        if self.legend and event.button() == Qt.LeftButton:
            self.mouseMoveEvent(event)
            if self.active is not None:
                row = self.legend[self.active][0]
                if isinstance(row, QPushButton):
                    row.click()

    def paintEvent(self, _event):
        total = self.total
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        rect = QRectF(0, (self.height() - 4) / 2, self.width(), 4)
        p.setBrush(self._track)
        p.drawRoundedRect(rect, 2, 2)
        if total > 0:
            from PySide6.QtGui import QPainterPath
            path = QPainterPath()
            path.addRoundedRect(rect, 2, 2)
            p.setClipPath(path)
            x = 0.0
            gap = 1.5
            for i, (value, colour) in enumerate(self._parts):
                w = self.width() * value / total
                if w <= 0:
                    continue
                p.setOpacity(1 if self.active in (None, i) else 0.42)
                p.setBrush(colour)
                span = max(w - (gap if x + w < self.width() else 0), 1)
                p.drawRect(QRectF(x, rect.top(), span, rect.height()))
                x += w
        p.end()


class LegendRing(Ring):
    """Share hover and click targets with the adjacent legend."""

    def __init__(self, parts, caption, size, buttons):
        super().__init__(parts, caption, size)
        self.buttons = buttons
        self.caption = caption
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

    def eventFilter(self, button, event):
        if event.type() == QEvent.Enter:
            self.highlight(self.buttons.index(button))
        elif event.type() == QEvent.Leave:
            self.highlight(None)
        return False

    def highlight(self, active):
        if self.active == active:
            return
        self.active = active
        for i, row in enumerate(self.buttons):
            row.setProperty("highlight", i == active)
            row.update()
        self.setText(self.caption if active is None else f"{self.parts[active][0]:.1%}")
        self.update()

    def mouseMoveEvent(self, event):
        self.highlight(self.slice_at(event.position()))

    def slice_at(self, position):
        point = position - QRectF(self.rect()).center()
        if self.width() / 4 < math.hypot(point.x(), point.y()) <= self.width() / 2:
            angle = math.atan2(point.x(), -point.y()) % math.tau
            offset = angle / math.tau
            for i, (fraction, _) in enumerate(self.parts):
                offset -= fraction
                if offset < 0:
                    return i
        return None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            i = self.slice_at(event.position())
            self.highlight(i)
            if i is not None and isinstance(self.buttons[i], QPushButton):
                self.buttons[i].click()

    def leaveEvent(self, event):
        self.highlight(None)


class ContentsRing(LegendRing):
    """Compare the selected types against the whole folder or archive."""

    def __init__(self, bar, rows, theme, by_count=False):
        super().__init__([], "", 84, [row[0] for row in bar.legend])
        self.bar, self.rows, self.theme = bar, rows, theme
        self.by_count = by_count
        self.setObjectName("contentsRing")
        self.setAccessibleName("File Type Share")
        self.title = FitLabel("")
        self.title.setObjectName("inspKey")
        self.amount = QLabel(objectName="ringAmount")
        bar.highlighted.connect(self.refresh)
        for button, *_ in bar.legend:
            if isinstance(button, QPushButton):
                button.toggled.connect(self.refresh)
        self.refresh()

    def highlight(self, active):
        self.bar.highlight(active)

    def refresh(self):
        picked = [i for i, (button, *_) in enumerate(self.bar.legend)
                  if isinstance(button, QPushButton) and button.isChecked()]
        lit = picked if self.bar.active is None else [self.bar.active]
        selected = [self.rows[i] for i in picked]
        total = sum(row[1] for row in selected) if selected else self.bar.total
        title = selected[0][0] if len(selected) == 1 else f"{len(selected)} Types" if selected else "All Types"
        self.parts = [(v / self.bar.total, colour if not lit or i in lit else self.theme["line"])
                      for i, (_, v, _, colour) in enumerate(self.rows)]
        # "100%" of everything says nothing, so with no row in hand name the biggest part.
        named = lit or [max(range(len(self.rows)), key=lambda i: self.rows[i][1])]
        share = sum(self.rows[i][1] for i in named) / self.bar.total
        text = f"{share:.0%}"
        if len(named) == 1:
            name = self.rows[named[0]][0].partition("  ·  ")[0]
            small = QFont(self.font())
            small.setPixelSize(10)
            name = QFontMetrics(small).elidedText(name, Qt.ElideRight, int(self.width() * 0.55))  # inside the hole
            text += f"<br><span style='font-size: 10px'>{html.escape(name)}</span>"
        self.setText(text)
        # Only a filter adds the total line: a hover must not move anything.
        for label in (self.title, self.amount):
            if not selected:
                label.hide()
            elif label.parent():  # shown before it has one, it would open as a window
                label.show()
        self.title.setText(title)
        if len(selected) == 1:
            amount = selected[0][2]  # already in its own unit: bytes, items or rows
        else:
            amount = plural(int(total), "item") if self.by_count else human_size(total)
        self.amount.setText(amount)
        self.setAccessibleDescription(f"{title} · {amount} · {self.text()}")
        self.update()


def _value_ink(label, colour, colours):
    token = next(("$" + key for key in ("warn", "danger", "ok", "ring", "text_muted")
                  if colours[key] == colour), colour)
    set_theme_style(label, Template(f"color: {token};"), colours)


def _swatch(colour):
    dot = QLabel()
    dot.setFixedSize(10, 10)
    set_theme_style(dot, f"background: {colour}; border-radius: 5px;", {})
    return dot


def _item(name, value, callback):
    """Use a native button only for rows that can be activated."""
    if callback is None:
        return QWidget()
    row = action_ui.FramedButton(objectName="inspItem")
    row.setAccessibleName(name)
    row.setAccessibleDescription(str(value))
    row.setCursor(Qt.PointingHandCursor)
    row.setMinimumHeight(24)
    row.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    # Do not pass Qt's checked state to callbacks that capture a line or path.
    row.clicked.connect(lambda: callback())
    return row


class FitLabel(QLabel):
    """Keep the full text available when a label has to shrink."""

    def __init__(self, text):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, text):
        self.setAccessibleName(text)
        self.setToolTip(f"<qt>{html.escape(text)}</qt>" if "<" in text else text)
        self._fit()

    def _fit(self):
        super().setText(self.fontMetrics().elidedText(
            self.accessibleName(), Qt.ElideMiddle, self.contentsRect().width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()


SECTION_ICONS = {
    "Frontmatter": "settings-2", "Readme": "book-open", "Agent Instructions": "list-tree", "Skill": "blocks",
    "Working Tree": "git-branch", "Selected Entry": "file-archive", "Shell Profile": "terminal",
    "Rust": "code-xml", "JavaScript": "code-xml", "TypeScript": "code-xml", "Print Size": "printer",
    **dict.fromkeys(("FITS", "HDF4", "HDF5", "netCDF"), "blocks"),
    **dict.fromkeys(("XML Schema", "WSDL", ".NET Resources", "XAML", "DTD", "IntelliJ Module",
                    "Visual C++ Project"), "code-xml"),
    "XLIFF": "languages", "Text Clipping": "clipboard-copy",
    **dict.fromkeys(("INI", "Configuration", "EditorConfig", "Java Properties", "Setup Information",
                    "ODBC Data Source", "Windows Registry", "Windows Theme", "Xcode Configuration"), "settings-2"),
    **dict.fromkeys(("CMake", "Protocol Buffers", "GraphQL", "Visual Studio Solution", "Less", "SCSS"), "code-xml"),
    **dict.fromkeys(("Java Archive", "Android Package", "iOS App", "Safari Extension", "Firefox Extension",
                    "Chrome Extension", "Opera Extension", "Office Theme", "Web Archive"), "package"),
    **dict.fromkeys(("Pages", "Numbers", "Keynote", "InDesign", "Entry", "Note", "RSS", "Atom", "Evernote"), "file-text"),
    **dict.fromkeys(("DBF", "SQLite WAL", "Microsoft Access", "OFX", "QFX", "Record", "Transaction"), "hard-drive"),
    "Git Attributes": "git-branch", "ELF": "blocks", "Java Class": "blocks", "WebAssembly": "blocks",
    "OPML": "list-tree", "Subscription": "list-tree", "Transaction Types": "chart-pie",
    "Compose": "layers", "Lockfile": "package", "BibTeX": "book-open", "Markdown": "book-open",
    "Byte Sample": "blocks", "Images": "image", "Sources": "package", "Decades": "history",
    "Status": "circle-check", "Most Depended On": "layers", "Networks": "git-merge",
    "Multiple Versions": "layers", "Frequent Authors": "info", "Contexts": "languages",
    "Licence": "book-open", "SSH Public Key": "lock-keyhole", "Git Ignore": "git-branch",
    "Paragraphs": "file-text", "Patterns": "funnel", "Symbolic Link": "arrow-up-right",
    "Vector": "layers", "Code Languages": "code-xml", "Dockerfile": "package",
    "Makefile": "terminal", "Run Target": "play", "SQL": "hard-drive",
    "Systemd Unit": "settings-2", "Desktop Entry": "app-window", "Array": "blocks",
    "Arrays": "layers", "Groups": "layers", "Summary": "info", "Duplicates": "files",
    "Schema": "list-tree", "Index Coverage": "chart-pie", "Relationships": "git-merge",
    "Highlight Range": "settings-2", "Tables": "layers", "Columns": "list-tree", "Details": "file-text",
    "Contents": "chart-pie", "Project Storage": "hard-drive", "File Types": "files",
    "Age": "history", "Storage": "hard-drive",
    "Breakdown": "chart-no-axes-column-decreasing", "Largest": "layers",
    "Newest": "clock-arrow-up", "Oldest": "history", "Largest Files": "layers",
    "Properties": "settings-2", "Permissions": "lock-keyhole", "Actions": "mouse-pointer-click",
    "File": "file-text", "Document": "book-open", "Outline": "list-tree", "Sections": "list-tree",
    "Browse": "search", "Archive": "archive", "Expanded Size": "hard-drive",
    "Package": "package", "Installation": "package", "Histogram": "activity",
    "Image": "image", "Camera": "camera", "Palette": "palette", "Embedded Preview": "eye",
    "Languages": "languages", "Repository": "git-branch", "Selection": "mouse-pointer-click",
    "Value Types": "blocks", "Node Levels": "layers", "Column": "chart-no-axes-column-decreasing",
    "Most Common": "activity", "Environment": "cpu", "Materials": "blocks", "Textures": "image",
    "Changes": "git-commit-horizontal", "Branches": "git-branch", "Remote": "repeat",
    "Tasks": "circle-check", "Cue Points": "music", "Overview": "list-tree",
    "Log Page": "file-text", "Linked Notes": "files", "Backlinks": "files",
    "Video": "film", "Audio": "music", "Subtitle": "file-text", "Data": "layers",
    "Container": "archive", "Chapters": "list-tree", "Attachments": "files",
    "Metadata": "info", "Message": "file-text", "Event": "clock-arrow-up",
    "Contact": "info", "Script": "terminal", "Code": "code-xml",
    "Git Changes": "git-commit-horizontal", "Views": "eye", "Project": "folder-open",
    "Translation": "languages", "Sheets": "layers", "Workbook": "layers",
    "Presentation": "layers",
}


class Inspector(QScrollArea):
    """The right-hand panel: titled sections of facts about the file."""

    def apply_theme(self, theme):
        self.theme = theme
        self.setStyleSheet(checkbox_style(theme))
        for head in self.findChildren(QPushButton, "inspHead"):
            self._header_icon(head)

    def _header_icon(self, head):
        title = head.accessibleName()
        symbol = SECTION_ICONS.get("Outline" if title.endswith(" Outline") else title, "file-text")
        colour = self.theme["ring"]
        if title in ("Properties", "Actions"):
            colour = self.theme["text_soft"]
        elif self.theme["accent"] == palette.AMBER:
            colour = palette.readable(head.property("warmAccent"), self.theme)
        head.setProperty("accent", colour)
        head.setIcon(control_icon(symbol, colour))
        icon = "chevron-down" if head.isChecked() else "chevron-right"
        head.findChild(QLabel, "inspArrow").setPixmap(control_icon(icon, self.theme["text_faint"]).pixmap(17))

    def __init__(self, theme: dict):
        super().__init__()
        self.setObjectName("inspector")
        self.apply_theme(theme)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFixedWidth(SIDE_WIDTH)
        self.setFrameShape(QFrame.NoFrame)
        self._body = QWidget()
        self._body.setObjectName("inspBody")
        self._lay = QVBoxLayout(self._body)
        self._lay.setSizeConstraint(QVBoxLayout.SetMinimumSize)
        self._lay.setContentsMargins(13, 6, 13, 10)
        self._lay.setSpacing(4)
        self._lay.addStretch(1)
        self.setWidget(self._body)
        self._section_layout = None
        self._sections = []
        self._collapsed = {"Properties"}
        self.tools = None
        self._closed_at_first = set()
        self._choices = {}

    def clear(self):
        if self.tools is not None:
            self.tools.drop()
        while self._lay.count():
            item = self._lay.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._lay.addStretch(1)
        self._collapsed.difference_update(b.accessibleName() for b in self._sections if b.isChecked())
        self._collapsed.update(b.accessibleName() for b in self._sections if not b.isChecked())
        self._sections.clear()
        self._section_layout = None

    def _add(self, widget):
        if self._section_layout is not None:
            self._section_layout.addWidget(widget)
        else:
            self._lay.insertWidget(self._lay.count() - 1, widget)
        return widget

    def _row(self, left, right=None, margins=(0, 0, 0, 0)):
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(*margins)
        lay.setSpacing(8)
        lay.addWidget(left, 1)
        if right is not None:
            lay.addWidget(right)
        return self._add(row)

    def section(self, title: str, note: str = "", *, hint: str = "", collapsed=False):
        if collapsed and title not in self._closed_at_first:
            self._closed_at_first.add(title)  # only until the reader opens it
            self._collapsed.add(title)
        self._section_layout = None
        if self._sections:
            rule = QFrame()
            rule.setObjectName("inspRule")
            rule.setFixedHeight(1)
            self._add(rule)
        self._section_layout = self._group(title, note, title not in self._collapsed, hint)

    def dynamic_section(self, title, populate):
        self.section(title)
        return self._dynamic_body(populate)

    def switch(self, title, labels, change, initial=0, *, trailing=None):
        strip = QFrame(objectName="seg", accessibleName=title)
        if trailing is None:
            self._add(strip)
        else:
            self._row(strip, trailing)
        layout = QHBoxLayout(strip)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(2)
        group = QButtonGroup(strip)
        for i, label in enumerate(labels):
            button = QPushButton(label, checkable=True, checked=i == initial)
            button.setCursor(Qt.PointingHandCursor)
            button.setAccessibleDescription(title)
            button.setToolTip(f"{title} · {label}")
            group.addButton(button, i)
            layout.addWidget(button, 1)
        group.idClicked.connect(change)

    def breakdown(self, title, labels, populate):
        current = self._choices.get(title)
        index = labels.index(current) if current in labels else 0

        def change(i):
            self._choices[title] = labels[i]
            refresh(labels[i])

        if len(labels) > 1:
            self.switch(title, labels, change, index)
        outer = self._section_layout
        self._section_layout = QVBoxLayout(self._add(QWidget()))
        self._section_layout.setContentsMargins(0, 0, 0, 0)
        self._section_layout.setSpacing(2)
        refresh = self._dynamic_body(populate)
        self._section_layout = outer
        refresh(labels[index])

    def overview(self, pages, title="Breakdown", *, measure=True):
        """One body with a tab per page and, when `measure`, one Size or Count button for all."""
        labels = list(pages)
        outer = self._section_layout

        def change(i):
            self._choices[title] = labels[i]
            refresh()

        def populate():
            current = self._choices.get(title)
            page = pages[current if current in pages else labels[0]]
            if measure:
                page(self._choices["Measure"])
            else:
                page()

        current = self._choices.get(title)
        frame = self._measure_button(lambda: refresh()) if measure else None
        self.switch(title, labels, change, labels.index(current) if current in pages else 0,
                    trailing=frame)
        self._section_layout = QVBoxLayout(self._add(QWidget()))
        self._section_layout.setContentsMargins(0, 0, 0, 0)
        self._section_layout.setSpacing(2)
        refresh = self._dynamic_body(populate)
        self._section_layout = outer
        refresh()

    def _measure_button(self, changed):
        button = QPushButton()
        button.setCursor(Qt.PointingHandCursor)
        frame = QFrame(objectName="seg")  # framed like the tabs beside it
        frame.setProperty("measure", True)
        QHBoxLayout(frame).addWidget(button)
        frame.layout().setContentsMargins(1, 1, 1, 1)

        def name_button():
            metric = self._choices.setdefault("Measure", "Size")
            button.setText(metric)
            button.setAccessibleName(f"Measure by {metric}")
            button.setToolTip(f"Measured by {metric.lower()}. Click to switch.")

        def measure():
            self._choices["Measure"] = "Count" if self._choices["Measure"] == "Size" else "Size"
            name_button()
            changed()

        name_button()
        button.clicked.connect(measure)
        return frame

    def _dynamic_body(self, populate):
        target = self._section_layout

        def refresh(*args):
            while target.count():
                child = target.takeAt(0).widget()
                child.hide()
                child.deleteLater()
            previous = self._section_layout
            self._section_layout = target
            try:
                populate(*args)
            finally:
                self._section_layout = previous
        return refresh

    def _expand(self, only=None, expanded=True):
        for head in self._sections:
            head.setChecked(head is only if only else expanded)

    def _group(self, title, note, expanded, hint=""):
        head = self._add(action_ui.FramedButton())
        head.setObjectName("inspHead")
        head.setAccessibleName(title)
        head.setAccessibleDescription(hint or note)
        if hint or note:
            head.setToolTip(f"<qt>{html.escape(hint or note)}</qt>")
        head.setAutoDefault(False)
        head.setCheckable(True)
        head.setChecked(expanded)
        head.setCursor(Qt.PointingHandCursor)
        nested = self._section_layout is not None
        if not nested:
            self._sections.append(head)
            head.setContextMenuPolicy(Qt.ActionsContextMenu)
            head.addAction("Only This Section", lambda: self._expand(head))
            head.addAction("Expand All", lambda: self._expand())
            head.addAction("Collapse All", lambda: self._expand(expanded=False))
        accents = (palette.ORANGE, palette.AMBER, palette.BLAZE, palette.SCARLET, palette.GRENADIER)
        head.setProperty("warmAccent", palette.BLAZE if nested else accents[(len(self._sections) - 1) % len(accents)])
        head.setIconSize(QSize(16, 16))
        layout = QHBoxLayout(head)
        layout.setContentsMargins(28, 2, 6, 2)
        layout.setSpacing(6)
        label = QLabel(title)
        label.setTextFormat(Qt.PlainText)
        label.setObjectName("inspTitle")
        label.setProperty("nested", nested)
        layout.addWidget(label)
        if note:
            right = FitLabel(note)
            right.setObjectName("inspNote")
            right.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
            layout.addWidget(right, 1)
        else:
            layout.addStretch()
        arrow = QLabel(objectName="inspArrow")
        layout.addWidget(arrow)
        for child in head.findChildren(QLabel):
            child.setAttribute(Qt.WA_TransparentForMouseEvents)
        head.setMinimumHeight(max(24, layout.minimumSize().height() + 2))
        group = self._add(QWidget())
        contents = QVBoxLayout(group)
        contents.setContentsMargins(10 if nested else 0, 0, 0, 0)
        contents.setSpacing(3)

        def toggle(opened):
            group.setVisible(opened)
            self._header_icon(head)

        toggle(expanded)
        head.toggled.connect(toggle)
        return contents

    @contextmanager
    def subsection(self, title, note="", *, expanded=True):
        parent = self._section_layout
        self._section_layout = self._group(title, note, expanded)
        try:
            yield
        finally:
            self._section_layout = parent

    def ranking(self, rows):
        """A list with optional relative size meters."""
        self._section_layout.setSpacing(2)
        for item, meter in rows:
            self.items([item])
            if meter:
                fraction, colour = meter
                bar = Bar(fraction, colour, self.theme["slider_groove"], height=3)
                bar.setToolTip(f"{fraction:.1%} of the largest file")
                self._add(bar)

    def kv(self, key: str, value, colour: str = None):
        k = QLabel(key)
        k.setTextFormat(Qt.PlainText)
        k.setObjectName("inspKey")
        v = FitLabel(str(value))
        v.setObjectName("inspVal")
        v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        if colour:
            _value_ink(v, colour, self.theme)
        row = self._row(k, v)
        row.layout().setStretch(0, 0)
        row.layout().setStretch(1, 1)
        return v

    def big(self, value: str, sub: str = "", *, saved=None):
        v = FitLabel(value)
        v.setObjectName("inspBig")
        if saved is None:
            self._add(v)
        else:
            ring = Ring([(saved / 100, palette.AMBER), (1 - saved / 100, self.theme["line"])],
                        "", 40)
            ring.setObjectName("compressionRing")
            ring.setAccessibleName(f"{saved:.1f}% saved")
            ring.setToolTip(ring.accessibleName())
            self._row(v, ring)
        if sub:
            s = QLabel(sub)
            s.setObjectName("inspSub")
            s.setWordWrap(True)
            self._add(s)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            for ring in self.findChildren(LegendRing):
                self._size_ring(ring)

    def _size_ring(self, ring):
        # Keep chart and legend on one line. Percentages remain in the tooltips.
        space = self.width() - (270 if isinstance(ring, ContentsRing) else 240)  # leave the names room
        if ring.objectName() == "valueTypes":
            for row in ring.buttons:
                row.findChild(QLabel, "inspNote").setVisible(self.width() >= 308)
        size = min(max(68, space), max(68, len(ring.buttons) * 25), 104)
        if ring.width() == size and ring.styleSheet():
            return
        ring.setFixedSize(size, size)
        set_theme_style(ring, f"font-size: {max(10, size // 6)}px; font-weight: 600;", self.theme)
        if isinstance(ring, ContentsRing):
            ring.refresh()

    def value_types(self, rows, *, on_select=None):
        total = sum(count for _, count in rows)
        if not total:
            return {}
        parts, descriptions, buttons = [], [], {}
        legend = QWidget()
        layout = QGridLayout(legend)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        digits = max(len(f"{count:,}") for _, count in rows)
        for i, (name, count) in enumerate(rows):
            colour = mark(VALUE_COLOUR[name], self.theme)
            parts.append((count / total, colour))
            descriptions.append(f"{name} {count:,} ({count / total:.1%})")
            action = (lambda value=name: on_select(value)) if on_select else None
            row = buttons[name] = _item(name, descriptions[-1], action)
            row.setToolTip(descriptions[-1] + (" · Jump to next" if action else ""))
            line = QHBoxLayout(row)
            line.setContentsMargins(5, 0, 5, 0)
            line.setSpacing(5)
            line.addWidget(_swatch(colour))
            label = QLabel(name, objectName="inspCount")
            line.addWidget(label)
            line.addWidget(QLabel(f"{count / total:.1%}", objectName="inspNote"))
            line.addStretch()
            amount = QLabel(f"{count:,}", objectName="inspCount")
            amount.setMinimumWidth(amount.fontMetrics().horizontalAdvance("0" * digits))
            amount.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            line.addWidget(amount)
            layout.addWidget(row, i, 0)
        chart = LegendRing(parts, f"{total:,}", 70, list(buttons.values()))
        for row in chart.buttons:
            row.installEventFilter(chart)
        chart.setObjectName("valueTypes")
        chart.setAccessibleName(plural(total, "node"))
        chart.setAccessibleDescription(" · ".join(descriptions))
        self._row(legend, chart)
        self._size_ring(chart)
        return buttons

    def meter_row(self, label, shown, fraction, *, colour=palette.BLAZE, action=None, dot=False):
        row = _item(label, shown, action)
        line = QHBoxLayout(row)
        line.setContentsMargins(5, 1, 5, 1)
        line.setSpacing(7)
        if dot:
            line.addWidget(_swatch(colour))
        name = FitLabel(label)
        name.setObjectName("inspCount")
        line.addWidget(name, 3)
        line.addWidget(QLabel(shown, objectName="inspKey"))
        bar = Bar(fraction, colour, self.theme["slider_groove"])
        bar.setAccessibleName(f"{label} · {shown}")
        line.addWidget(bar, 4)
        return row, bar

    def bars(self, rows, *, on_select=None, categories=False):
        top = max((count for _, count in rows), default=0) or 1
        if self._section_layout is not None:
            self._section_layout.setSpacing(2)
        buttons = {}
        for i, (label, count) in enumerate(rows):
            action = (lambda value=label: on_select(value)) if on_select else None
            colour = FIRE_RAMP[min(i, len(FIRE_RAMP) - 1)] if categories and len(rows) > 1 else palette.AMBER
            row, _ = self.meter_row(label, f"{count:,}", count / top, colour=colour, action=action, dot=True)
            buttons[label] = self._add(row)
        return buttons

    def ratio(self, first, second, count, total):
        if not total:
            return
        parts = [(count, palette.ORANGE), (total - count, palette.SCARLET)]
        bar = self._add(StackBar(parts, self.theme["slider_groove"]))
        keys = [(f"{name} {n / total:.1%}", colour) for name, (n, colour) in zip((first, second), parts)]
        bar.setAccessibleName(" · ".join(text for text, _ in keys))
        bar.setToolTip(bar.accessibleName())
        self.legend(keys)

    def legend(self, entries):
        """Keep short labels beside their keys, wrapping pairs in a narrow panel."""
        grid = QGridLayout(self._add(QWidget()))
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        for i, (text, colour) in enumerate(entries):
            line = QHBoxLayout()
            line.setSpacing(5)
            line.addWidget(_swatch(colour))
            label = QLabel(text, objectName="inspNote")
            label.setWordWrap(True)
            line.addWidget(label)
            grid.addLayout(line, i // 2, i % 2, Qt.AlignRight if i % 2 else Qt.AlignLeft)

    def contents(self, categories, chips, metrics, metric=None):
        """categories: {name: (size, ..., count)}. Draws `metric`, or a switch between `metrics`."""
        def draw(metric):
            column = metrics.index(metric)
            rows = []
            for name, colour in CATEGORIES:
                if name in categories:
                    values = categories[name]
                    size, count = values[column], values[-1]
                    label = name if metric == "Count" else f"{name}  ·  {count:,}"
                    amount = plural(count, "item") if metric == "Count" or not size else human_size(size)
                    rows.append((label, size, amount, mark(colour, self.theme)))
            rows.sort(key=lambda row: -row[1])
            self.stack(rows, chips, by_count=metric == "Count")

        if metric:
            draw(metric)
        else:
            self.breakdown("Measure Contents", metrics, draw)

    def stack(self, rows, chips=None, *, by_count=False, on_select=None, selected=None, ring=True):
        """rows: [(label, amount, shown, colour)], a breakdown of a whole."""
        rows = [r for r in rows if r[1] > 0 or chips or on_select]
        if not rows:
            return
        bar = StackBar([(r[1], r[3]) for r in rows], self.theme["line"])
        legend = []
        if not bar.total:
            bar.hide()
        bar.setMouseTracking(bool(chips or on_select))
        bar.setAccessibleName(", ".join(f"{name} · {value}" for name, _, value, _ in rows))
        for label, amount, shown, colour in rows:
            name = FitLabel(label) if on_select or chips else QLabel(label)
            name.setObjectName("inspKey")
            percent = f"{amount / bar.total:.1%}" if bar.total else shown
            if ring and bar.total:
                shown = f"{shown} · {amount / bar.total:.0%}"
            val = QLabel(shown)
            val.setObjectName("inspVal")
            chip = chips.get(label.partition("  ·  ")[0]) if chips else None
            action = chip.click if chip else None
            if on_select:
                action = lambda key=label: on_select(key)
            row = _item(label, f"{shown} · {percent}", action)
            if chips or on_select:
                bar.legend.append((row, val, shown, percent))
                row.installEventFilter(bar)
            if action:
                row.setCheckable(True)
                bar.setCursor(Qt.PointingHandCursor)
                if chip:
                    row.setChecked(chip.isChecked())
                    chip.toggled.connect(row.setChecked)
                else:
                    row.setChecked(label == selected)
                    row.setAutoExclusive(True)
            lay = QHBoxLayout(row)
            pad = 4 if action else 0
            lay.setContentsMargins(pad, 1, pad, 1)
            lay.setSpacing(5)
            lay.addWidget(_swatch(colour))
            lay.addWidget(name, 1)
            lay.addWidget(val)
            legend.append(row)
        if ring and len(rows) > 1 and (chips or on_select) and bar.total:
            ring = ContentsRing(bar, rows, self.theme, by_count)
            bar.setObjectName("shareBar")
            summary = self._row(ring.title, ring.amount)
            summary.layout().insertWidget(1, bar, 1)
            details = QWidget()
            layout = QVBoxLayout(details)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(1)
            layout.setAlignment(Qt.AlignVCenter)
            for row in legend:
                layout.addWidget(row)
            self._row(details, ring)
            self._size_ring(ring)
            blocks = gauges.Blocks(rows, self.theme)
            self._add(blocks)
            self._chart_switch(ring, bar, blocks)
        else:
            self._add(bar)
            for row in legend:
                self._add(row)
        return bar

    def ranked(self, rows, name, title, hint=""):
        """The largest first: rows of (label, size, words for the size)."""
        self.section(title, hint=hint)
        box = QWidget(objectName=name)
        lines = QVBoxLayout(box)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(2)
        box.rows = sorted(rows, key=lambda row: -row[1])[:8]
        top = box.rows[0][1] or 1
        for label, size, shown in box.rows:
            row, _ = self.meter_row(label, shown, size / top, colour=palette.AMBER)
            lines.addWidget(row)
        box.setAccessibleName(", ".join(f"{label} · {shown}" for label, _, shown in box.rows))
        self._add(box)

    def _chart_switch(self, ring, bar, blocks):
        """Ring, bar or treemap, remembered for the next preview."""
        from qv.app.window import SETTINGS

        styles = ("ring", "bars", "treemap")

        def show(style):
            ring.setVisible(style == "ring")
            bar.setVisible(style == "bars")  # the ring and the treemap already say it
            blocks.setVisible(style == "treemap")

        def choose(index):
            SETTINGS["breakdown_chart"] = styles[index]
            config.save({"breakdown_chart": styles[index]}, config.CONFIG_FILE)
            show(styles[index])

        style = SETTINGS["breakdown_chart"] if SETTINGS["breakdown_chart"] in styles else "ring"
        self.switch("Chart", ("Ring", "Bars", "Treemap"), choose, styles.index(style))
        show(style)

    def items(self, rows):
        """rows: [(QIcon or None, name, value, callback or None)]."""
        widgets = []
        for icon, name, value, callback in rows:
            row = _item(name, value, callback)
            lay = QHBoxLayout(row)
            lay.setContentsMargins(6, 2, 6, 2)
            lay.setSpacing(8)
            if icon is not None:
                pic = QLabel()
                pic.setPixmap(icon.pixmap(16, 16))
                pic.setFixedWidth(18)
                lay.addWidget(pic)
            label = FitLabel(name)
            label.setObjectName("inspVal")
            val = QLabel(value)
            val.setObjectName("inspKey")
            lay.addWidget(label, 1)
            lay.addWidget(val)
            widgets.append(self._add(row))
        return widgets

    def symbols(self, rows):
        """rows: [(badge, name, right, level, callback)] — an outline."""
        from PySide6.QtWidgets import QLineEdit, QToolButton

        symbols = {"§": ("Section", "layers"), "f": ("Function", "code-xml"),
                   "target": ("Target", "terminal"), "variable": ("Variable", "code-xml"),
                   "stage": ("Stage", "package"), "mod": ("Module", "folder"),
                   "struct": ("Struct", "blocks"), "trait": ("Trait", "blocks"),
                   "enum": ("Enum", "list-tree"), "class": ("Class", "blocks"),
                   "type": ("Type", "blocks"), "interface": ("Interface", "blocks"),
                   "export": ("Export", "arrow-up-right"), "alias": ("Alias", "terminal"),
                   "option": ("Option", "settings-2"), "key": ("Key", "settings-2"),
                   "pattern": ("Pattern", "file-text"), "exception": ("Exception", "arrow-up-right"),
                   "paragraph": ("Paragraph", "file-text"),
                   "F": ("Function", "code-xml"), "C": ("Class", "blocks"), "N": ("Namespace", "folder")}
        fallback = ("Symbol", "file-text")
        counts = Counter(symbols.get(row[0], fallback)[0] for row in rows)
        colours = {kind: CHART_COLOURS[i % len(CHART_COLOURS)] for i, kind in enumerate(counts)}
        colours.update(Pattern=self.theme["text_muted"], Paragraph=self.theme["text_muted"],
                       Exception=palette.BLAZE)
        if len(counts) > 1 and "Pattern" not in counts:
            bar = self._add(StackBar([(n, colours[kind]) for kind, n in counts.items()],
                                     self.theme["slider_groove"]))
            bar.setAccessibleName(", ".join(f"{kind} · {n:,}" for kind, n in counts.items()))
            bar.setToolTip(bar.accessibleName())
            self.legend([(f"{kind} · {n:,}", colours[kind]) for kind, n in counts.items()])
        entries = []
        search = None
        if len(rows) >= 8:
            search = self._add(QLineEdit(objectName="outlineSearch", placeholderText="Filter Outline"))
            search.setAccessibleName("Filter Outline")
            search.setClearButtonEnabled(True)
            empty = self._add(QLabel("No matches", objectName="inspSub"))
            empty.hide()

            def first():
                match = next((w for w, *_ in entries if not w.isHidden()), None)
                if match:
                    match.click()

            search.returnPressed.connect(first)

        def update():
            query = search.text().strip().casefold() if search else ""
            hidden_below = None
            found = False
            for widget, depth, fold in entries:
                if fold:
                    fold.setVisible(not query)
                if query:
                    match = query in widget.accessibleName().casefold()
                    widget.setVisible(match)
                    found |= match
                    continue
                if hidden_below is not None and depth > hidden_below:
                    widget.hide()
                    continue
                widget.show()
                hidden_below = depth if fold and not fold.isChecked() else None
                if fold:
                    icon = "chevron-down" if fold.isChecked() else "chevron-right"
                    fold.setIcon(control_icon(icon, self.theme["text_faint"]))
            if search:
                empty.setVisible(bool(query) and not found)

        if search:
            search.textChanged.connect(update)

        for i, (badge, name, right, level, callback) in enumerate(rows):
            row = _item(name, right, callback)
            lay = QHBoxLayout(row)
            lay.setContentsMargins(2 + 14 * min(level, 4), 1, 2, 1)
            lay.setSpacing(8)
            kind, symbol = symbols.get(badge, fallback)
            tag = QLabel()
            tag.setObjectName("inspBadge")
            tag.setToolTip(kind)
            tag.setPixmap(control_icon(symbol, colours[kind]).pixmap(16))
            tag.setFixedSize(20, 20)
            row.setAccessibleDescription(f"{kind} {right}")
            row.setToolTip(html.escape(f"{kind} · {name}  {right}"))
            tag.setAlignment(Qt.AlignCenter)
            label = FitLabel(name)
            label.setObjectName("inspSym")
            num = QLabel(str(right))
            num.setObjectName("inspLine")
            lay.addWidget(tag)
            lay.addWidget(label, 1)
            lay.addWidget(num)
            toggle = None
            if i + 1 < len(rows) and rows[i + 1][3] > level:
                toggle = QToolButton(objectName="outlineFold")
                toggle.setAccessibleName(f"Toggle {name}")
                toggle.setAutoRaise(True)
                toggle.setCheckable(True)
                toggle.setChecked(True)
                toggle.setIcon(control_icon("chevron-down", self.theme["text_faint"]))
                toggle.setIconSize(QSize(14, 14))
                toggle.setFixedSize(24, 24)
                toggle.toggled.connect(update)
                lay.addWidget(toggle)
            entries.append((row, level, toggle))
            self._add(row)

    def card(self, text: str):
        label = QLabel(text)
        label.setObjectName("inspCard")
        label.setWordWrap(True)
        self._add(label)

    def field(self, text: str, on_copy, *, path=False):
        """A plain file path or a monospaced command or selector."""
        box = FitLabel(text)
        box.setObjectName("inspKey" if path else "inspField")
        box.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._row(box, self._copy_button("Copy Path" if path else "Copy", on_copy, path))

    def node_path(self, labels, selector, jump, on_copy):
        box = QFrame(objectName="nodePath")
        box.setToolTip(html.escape(selector))
        row = QHBoxLayout(box)
        row.setContentsMargins(4, 1, 5, 1)
        row.setSpacing(2)
        for i in range(len(labels) - 1):
            if i and i != len(labels) - 2:
                continue
            label = labels[i]
            if i > 1:
                more = action_ui.FramedButton("…", accessibleName="Parent Nodes")
                menu = QMenu(more)
                for index, parent in enumerate(labels[1:-2], 1):
                    action = menu.addAction(parent.replace("&", "&&"))
                    action.triggered.connect(lambda _, n=index: jump(n))
                more.setMenu(menu)
                row.addWidget(more)
            button = action_ui.FramedButton(accessibleName="Go to " + label)
            button.setText(button.fontMetrics().elidedText(label, Qt.ElideMiddle, 68).replace("&", "&&"))
            button.setToolTip(html.escape(label))
            button.clicked.connect(lambda _, n=i: jump(n))
            row.addWidget(button)
            row.addWidget(QLabel("›", objectName="inspNote"))
        current = FitLabel(labels[-1])
        current.setObjectName("nodeName")
        row.addWidget(current, 1, Qt.AlignLeft)
        row.addWidget(self._copy_button("Copy JSONPath", on_copy))
        self._add(box)

    def _copy_button(self, title, on_copy, path=False):
        btn = action_ui.FramedButton(variant="ghost")
        ink = "text_faint" if path else "text"
        btn.set_theme_icon("copy", self.theme, ink)
        btn.setAccessibleName(title)
        btn.setObjectName("inspCopy")
        btn.setFlat(path)
        btn.setFixedSize(QSize(24, 24) if path else QSize(26, 24))
        if path:
            btn.setIconSize(QSize(14, 14))
        btn.setToolTip(btn.accessibleName())

        timer = QTimer(btn, singleShot=True)

        def feedback(copied):
            btn.set_theme_icon("circle-check" if copied else "copy", self.theme, "ok" if copied else ink)
            btn.setAccessibleDescription("Copied" if copied else "")

        def copy():
            on_copy()
            feedback(True)
            timer.start(1100)

        timer.timeout.connect(lambda: feedback(False))
        btn.clicked.connect(copy)
        return btn

    def file_actions(self, actions, open_menu=None, *, icons=None, groups=None):
        buttons = {}
        if self.tools is not None:
            for label, callback in actions:
                if label in PREVIEW_ACTIONS and callback is not None:
                    buttons[label] = self.tools.action(label, callback, icons.get(label) if icons else None)
            actions = [pair for pair in actions if pair[0] not in buttons]
        if not actions:
            return buttons
        rows = self._add(action_ui.ActionGrid())
        if open_menu:
            rows.setObjectName("fileActions")
        limit = 6
        if groups and len(actions) > limit and groups[actions[5][0]] == groups[actions[6][0]] != groups[actions[4][0]]:
            limit += 1  # Keep the last pair together.
        visible = []
        for label, callback in actions[:limit]:
            button = action_ui.button(label, self.theme, icons.get(label) if icons else None)
            buttons[label] = button
            if callback is None:
                button.setProperty("popup", True)
                button.setProperty("primary", True)
                button.setMenu(open_menu(button))
            else:
                button.clicked.connect(callback)
            visible.append((button, groups[label] if groups else None))
        if len(actions) > limit:
            button = action_ui.button("More Actions", self.theme)
            button.setProperty("popup", True)
            menu = QMenu(button)
            menu.setAccessibleName("More Actions")
            previous = None
            for label, callback in actions[limit:]:
                if groups and previous is not None and groups[label] != previous:
                    menu.addSeparator()
                previous = groups[label] if groups else None
                if callback is None:
                    menu.addMenu(open_menu(menu))
                else:
                    item = menu.addAction(label.replace("&", "&&"))
                    item.setIcon(control_icon(action_ui.symbol(label), self.theme["text"], self.theme["sel_text"]))
                    item.triggered.connect(callback)
            action_ui.decorate(menu, self.theme)
            button.setMenu(menu)
            visible.append((button, None))
        if groups:
            visible.sort(key=lambda pair: pair[0].menu() is None)
        for button, group in visible:
            rows.add(button, group)
        return buttons

    def note(self, text: str):
        label = QLabel(text)
        label.setObjectName("inspSub")
        label.setWordWrap(True)
        self._add(label)


class Shell(QWidget):
    """Stats bar, view, inspector and status line, in one widget."""

    mode_changed = Signal(str)
    side_toggled = Signal(bool)
    side_resized = Signal(int)

    def __init__(self, theme: dict, icon_name: str, modes=(), mode=None,
                 side: bool = True, side_open: bool = True, preferences=None):
        super().__init__()
        self.theme = theme
        prefs = preferences or {}
        self.duration = 0 if prefs.get("reduced_motion") == "on" else prefs.get("animation_ms", 0)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.bar = InfoBar(icon_name)
        outer.addWidget(self.bar)
        self.banner = Banner(theme)
        outer.addWidget(self.banner)
        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)
        self._body = QVBoxLayout()
        self._body.setContentsMargins(0, 0, 0, 0)
        self._main = QWidget()
        main = QVBoxLayout(self._main)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        self.tools = PreviewTools(theme, prefs.get("button_labels", "icons"), self, self.duration)
        self._above = QVBoxLayout()
        main.addLayout(self._above)
        main.addLayout(self._body, 1)
        middle.addWidget(self._main, 1)
        self._side_lay = QVBoxLayout()
        self._side_lay.setContentsMargins(0, 0, 0, 0)
        self.divider = preview_layout.Divider(self)
        middle.addWidget(self.divider)
        middle.addLayout(self._side_lay)
        outer.addLayout(middle, 1)
        self.status = StatusBar()
        self.status.hide()
        main.addWidget(self.status)
        self.zoom = QWidget()
        self.zoom.setObjectName("zoomTools")
        tools = QHBoxLayout(self.zoom)
        tools.setContentsMargins(0, 0, 0, 0)
        tools.setSpacing(6)
        self.zoom.hide()
        outer.addWidget(self.zoom)

        self.segmented = None
        self._modes = {name: ModeTab(name, theme["text"]) for name in modes}
        self.current_mode = None
        if modes:
            self.segmented = Segmented(self._modes.values(), self.activate_mode)
            self.bar.add_control(self.segmented)
            self.segmented.picker.addItems(modes)
            self.set_mode(mode if mode in self._modes else modes[0])
        self.inspector = Inspector(theme)
        self.apply_density(prefs)
        self.initial_width = self.side_width = SIDE_WIDTH
        self._side = self.inspector
        self._side_lay.addWidget(self.inspector)
        self.side_btn = None
        if side:
            self.side_btn = self.bar.add_button("", "Sidebar", checkable=True)
            self.side_btn.setIcon(control_icon("panel-right", theme["text"]))
            self.side_btn.setChecked(side_open)
            self.side_btn.toggled.connect(self._toggle_side)
        self.narrow = self._beside = False
        self._show_side(side and side_open)
        # From here on, buttons belong to the preview's own group.
        self.bar.tools = self.tools
        self.inspector.tools = self.tools
        self.tools.setFixedHeight(PreviewTools.HIGH)
        self.bar._controls.insertWidget(0, self.tools, 0, Qt.AlignVCenter)

    def refresh_icon(self, colours):
        self.theme = self.bar.theme = self.tools.colours = colours
        if self.side_btn:
            self.side_btn.setIcon(control_icon("panel-right", colours["text"]))
        for name, button in self._modes.items():
            if name in MODE_ICONS:
                button.setIcon(control_icon(MODE_ICONS[name], colours["text"]))

    def apply_density(self, prefs):
        set_theme_style(self, interface_style(STYLE.template, prefs, self.theme), self.theme)
        self.bar.configure(prefs, self.theme)
        self.inspector._lay.setSpacing({"compact": 3, "spacious": 10}.get(prefs.get("density"), 6))

    def set_side_width(self, width):
        self.side_width = max(250, min(460, int(width)))
        self._show_side(self._side.isVisibleTo(self))
        self.side_resized.emit(self.side_width)

    @property
    def available_modes(self):
        return tuple(name for name, button in self._modes.items()
                     if not button.isHidden() and button.isEnabled())

    def set_mode_visible(self, mode, visible):
        self._modes[mode].setVisible(visible)
        self.segmented.updateGeometry()
        self.segmented.fit()
        self._sync_modes()

    def set_mode_enabled(self, mode, enabled):
        self._modes[mode].setEnabled(enabled)
        self._sync_modes()

    def _sync_modes(self):
        modes = self.available_modes
        picker = self.segmented.picker
        picker.clear()
        picker.addItems(modes)
        if self.current_mode in modes:
            picker.setCurrentText(self.current_mode)
        elif modes:
            self.activate_mode(modes[0])
        else:
            self.current_mode = None

    def set_mode(self, mode):
        """Synchronise the chooser without asking the preview to switch."""
        if mode not in self.available_modes:
            return False
        previous = self._modes.get(self.current_mode)
        self.current_mode = mode
        self._modes[mode].setChecked(True)
        self.segmented.relayout()  # the current tab is wider, so measure after it moves
        self.segmented.indicate(previous, self._modes[mode], self.duration)
        self.segmented.picker.setCurrentText(mode)
        if hasattr(self, "tools"):
            self.tools.close_panel()
        return True

    def activate_mode(self, mode):
        before = self.body()
        if (self.duration and before and mode in self.available_modes and mode != self.current_mode
                and before.isVisible() and before.width()*before.height()*before.devicePixelRatioF()**2 <= 3000000):
            preview_layout.Transition(self, before, self.duration)
        if self.set_mode(mode):
            self.mode_changed.emit(mode)

    def present(self, enabled):
        self.bar.setVisible(not enabled)
        self.tools.presenting = enabled
        self.tools.sync()
        if hasattr(self, "path_bar"):
            self.path_bar.setVisible(not enabled)
        self.status.setFixedHeight(0 if enabled else StatusBar.HEIGHT)
        visible = not enabled and bool(self.side_btn and self.side_btn.isChecked())
        self._show_side(visible)
        self.side_toggled.emit(visible)

    def _toggle_side(self, on: bool):
        self._show_side(on)
        self.side_toggled.emit(on)

    def _show_side(self, on):
        """Beside the preview, or in its place when both do not fit."""
        cover = self.narrow and not self._beside
        for side in {self._side, self.inspector}:
            if cover:
                side.setMinimumWidth(0)
                side.setMaximumWidth(16777215)
            else:
                side.setFixedWidth(self.side_width)
        self._side.setVisible(on)
        self.divider.setVisible(on and not cover)
        self._main.setVisible(not (on and cover))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        narrow = self.width() < self.side_width + MAIN_MIN
        if self.side_btn is None or narrow == self.narrow:
            return
        if narrow:
            self._wide_open = self.side_btn.isChecked()
        self.narrow = narrow
        on = self.side_btn.isChecked() if self._beside else not narrow and self._wide_open
        with QSignalBlocker(self.side_btn):
            self.side_btn.setChecked(on)
        self._show_side(on and not self.bar.isHidden())

    def set_pills(self, widget):
        self._above.addWidget(widget)

    def set_body(self, widget):
        while self._body.count():
            item = self._body.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._body.addWidget(widget, 1)

    def body(self):
        item = self._body.itemAt(0) if self._body.count() else None
        return item.widget() if item is not None else None

    def set_side(self, widget, beside=False):
        """Swap the inspector for another sidebar; beside: it is no use without the preview in sight."""
        self._beside = beside
        visible = not self.bar.isHidden() and self.side_btn is not None and self.side_btn.isChecked()
        self._side_lay.removeWidget(self._side)
        self._side.hide()
        self._side = widget
        self._side_lay.addWidget(widget)
        self._show_side(visible)


FRACTION_ROLE = Qt.UserRole + 1
WARN_ROLE = Qt.UserRole + 2


class MeterDelegate(QStyledItemDelegate):
    """A column cell drawn as a short bar and a number after it.

    The fraction (0..1) rides on FRACTION_ROLE; a truthy WARN_ROLE paints
    the bar and the number in the warning colour.
    """

    def __init__(self, theme: dict, parent=None):
        super().__init__(parent)
        self.theme = theme

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        opt.text = ""
        widget = opt.widget
        style = widget.style() if widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter,
                          widget)
        rect = opt.rect.adjusted(8, 0, -8, 0)
        warn = bool(index.data(WARN_ROLE))
        frac = index.data(FRACTION_ROLE)
        text_w = 64
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        if isinstance(frac, (int, float)) and rect.width() > text_w + 30:
            bar_w = rect.width() - text_w - 10
            y = rect.center().y() - 2
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.theme["line"]))
            painter.drawRoundedRect(QRectF(rect.left(), y, bar_w, 4), 2, 2)
            painter.setBrush(QColor(self.theme["warn"] if warn
                                    else self.theme["text_muted"]))
            fill = max(min(float(frac), 1.0), 0.0) * bar_w
            if fill > 0:
                painter.drawRoundedRect(QRectF(rect.left(), y, max(fill, 4), 4),
                                        2, 2)
        selected = opt.state & QStyle.StateFlag.State_Selected
        colour = (self.theme["sel_text"] if selected else
                  self.theme["warn"] if warn else self.theme["text_faint"])
        painter.setPen(QColor(colour))
        font = painter.font()
        font.setBold(warn)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignRight | Qt.AlignVCenter, text)
        painter.restore()

    def sizeHint(self, option, index):
        hint = super().sizeHint(option, index)
        return QSize(max(hint.width(), 150), hint.height())


class SizeBarDelegate(QStyledItemDelegate):
    """A share-of-the-largest line under the number, so the column stays as narrow as before."""

    def __init__(self, theme: dict, parent=None):
        super().__init__(parent)
        self.theme = theme

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        fraction = index.data(FRACTION_ROLE)
        if not isinstance(fraction, float) or fraction <= 0:
            return
        width = max(min(fraction, 1.0) * (option.rect.width() - 8), 3)
        painter.fillRect(QRectF(option.rect.right() - 3 - width, option.rect.bottom() - 2, width, 2),
                         QColor(self.theme["text_muted"]))


class FolderTree(QTreeWidget):
    """Drops the least needed columns before the names get squeezed."""

    NAME_WIDTH = 120
    PRIORITY = (1, 3, 2, 4)  # Size, Modified, Kind, Items: most needed first

    def __init__(self, parent=None, *, priority=PRIORITY):
        super().__init__(parent)
        self.priority = priority

    def fit_columns(self):
        header = self.header()
        spare = self.viewport().width() - self.NAME_WIDTH
        for column in self.priority:
            if column < self.columnCount():
                self.setColumnHidden(column, False)
                if header.sectionResizeMode(column) == QHeaderView.Fixed:
                    width = header.sectionSize(column)
                else:
                    width = max(self.sizeHintForColumn(column), header.sectionSizeHint(column))
                spare -= width
                self.setColumnHidden(column, spare < 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_columns()


SORT_ROLE = Qt.UserRole + 6   # a number (or tuple) to sort a column by
DIR_ROLE = Qt.UserRole + 7    # truthy for folders, which sort first
PIN_ROLE = Qt.UserRole + 8    # truthy for pinned names, which stay on top


def natural(name):
    """Sort key that reads digit runs as numbers: file2 before file10."""
    return [int(part) if i % 2 else part for i, part in enumerate(re.split(r"([0-9]+)", name.casefold()))]


class SortItem(QTreeWidgetItem):
    """Sorts by the numbers behind the text; pinned rows, then folders, stay on top."""

    def __lt__(self, other):
        tree = self.treeWidget()
        column = tree.sortColumn() if tree is not None else 0
        descending = tree is not None and (
            tree.header().sortIndicatorOrder() == Qt.DescendingOrder)
        on_top = [PIN_ROLE]
        if tree is None or tree.property("foldersFirst") is not False:
            on_top.append(DIR_ROLE)
        for role in on_top:
            mine, theirs = bool(self.data(0, role)), bool(other.data(0, role))
            if mine != theirs:
                # On top whichever way the column is sorted.
                return mine if not descending else theirs
        a, b = self.data(column, SORT_ROLE), other.data(column, SORT_ROLE)
        if a is not None and b is not None and a != b:
            return a < b
        return natural(self.text(0)) < natural(other.text(0))


def short_number(value) -> str:
    if isinstance(value, float):
        if abs(value) >= 1000:
            return f"{value:,.0f}"
        return f"{value:.4g}" if abs(value) < 1 else f"{value:.1f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def short_date(value: str) -> str:
    value = str(value)
    return value[:10] if value.endswith("T00:00:00") or len(value) <= 10 else value.replace("T", " ")[:16]


class StatHeader(QHeaderView):
    """A table's column header with each column's type, range and shape.

    Three lines per column: the name, a one-line summary ("Decimal, 11.5 to
    17.4"), and a small histogram for numbers and dates (or bars for the
    commonest text values) with the range under it.
    """

    HEIGHT = 84
    GLYPH = {"Integer": "#", "Decimal": "#", "Date": "◷", "Text": "Aa",
             "Boolean": "◐", "Empty": "∅"}

    def __init__(self, theme: dict, names: list, stats: list, parent=None):
        super().__init__(Qt.Horizontal, parent)
        self.theme = theme
        self.names = names
        self.stats = stats
        self.setSectionsClickable(True)
        self.setHighlightSections(False)
        self.setDefaultAlignment(Qt.AlignLeft)
        self.setMinimumSectionSize(90)
        # The section paint is all custom; the stylesheet's section rule
        # would otherwise draw its own background and text under it.
        set_theme_style(self, Template("QHeaderView::section { background: transparent;"
                                       " border: none; padding: 0; color: transparent; }"), theme)

    def sizeHint(self):
        hint = super().sizeHint()
        return QSize(hint.width(), self.HEIGHT)

    def sectionSizeFromContents(self, index):
        hint = super().sectionSizeFromContents(index)
        name = self.names[index] if index < len(self.names) else ""
        width = self.fontMetrics().horizontalAdvance(name) + 48
        return QSize(max(hint.width(), width, 130), self.HEIGHT)

    def summary(self, index) -> str:
        st = self.stats[index] if index < len(self.stats) else {}
        kind = st.get("type", "")
        if kind in ("Integer", "Decimal") and "min" in st:
            return f"{kind}, {short_number(st['min'])} to {short_number(st['max'])}"
        if kind == "Date" and "min" in st:
            return f"Date, {short_date(st['min'])} to {short_date(st['max'])}"
        if kind in ("Text", "Boolean"):
            return f"{kind}, {st.get('unique', 0):,} unique"
        return kind

    def paintSection(self, painter, rect, index):
        if not rect.isValid():
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(rect, QColor(self.theme["bg"]))
        painter.setPen(QColor(self.theme["line"]))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        painter.drawLine(rect.topRight(), rect.bottomRight())
        st = self.stats[index] if index < len(self.stats) else {}
        kind = st.get("type", "")
        numeric = kind in ("Integer", "Decimal")
        inner = rect.adjusted(10, 8, -10, -6)
        font = QFont(self.font())
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() + 0.5)
        painter.setFont(font)
        glyph = self.GLYPH.get(kind, "")
        painter.setPen(QColor(self.theme["text_muted"]))
        line = QRect(inner.left(), inner.top(), inner.width(), 18)
        flags = (Qt.AlignRight if numeric else Qt.AlignLeft) | Qt.AlignVCenter
        name = self.names[index] if index < len(self.names) else ""
        metrics = painter.fontMetrics()
        name_w = metrics.horizontalAdvance(name)
        glyph_font = QFont(self.font())
        glyph_font.setPointSizeF(max(glyph_font.pointSizeF() - 1, 7))
        if numeric:
            painter.setPen(QColor(self.theme["text_bright"]))
            painter.drawText(line, flags, metrics.elidedText(
                name, Qt.ElideRight, line.width() - 16))
            painter.setFont(glyph_font)
            painter.setPen(QColor(self.theme["text_muted"]))
            painter.drawText(line.adjusted(0, 0, -min(name_w, line.width() - 16) - 6, 0),
                             flags, glyph)
        else:
            painter.setFont(glyph_font)
            painter.drawText(line, flags, glyph)
            painter.setFont(font)
            painter.setPen(QColor(self.theme["text_bright"]))
            painter.drawText(line.adjusted(20, 0, 0, 0), flags, metrics.elidedText(
                name, Qt.ElideRight, line.width() - 20))
        small = QFont(self.font())
        small.setPointSizeF(max(small.pointSizeF() - 1.5, 7))
        painter.setFont(small)
        painter.setPen(QColor(self.theme["text_faint"]))
        line = QRect(inner.left(), inner.top() + 19, inner.width(), 16)
        painter.drawText(line, flags, painter.fontMetrics().elidedText(
            self.summary(index), Qt.ElideRight, line.width()))
        chart = QRectF(inner.left(), inner.top() + 40, inner.width(), 18)
        hist = st.get("hist")
        bars = None
        if hist:
            bars = hist
        elif st.get("top"):
            bars = [c for _v, c in st["top"]]
        if bars:
            top = max(bars) or 1
            gap = 1.5
            w = (chart.width() - gap * (len(bars) - 1)) / len(bars)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.theme["text_muted"]))
            for i, count in enumerate(bars):
                h = max(chart.height() * count / top, 1.5 if count else 0)
                painter.drawRect(QRectF(chart.left() + i * (w + gap),
                                        chart.bottom() - h, max(w, 1), h))
            painter.setPen(QColor(self.theme["text_muted"]))
            low = QRect(int(chart.left()), int(chart.bottom()) + 1,
                        int(chart.width()), 13)
            if "min" in st and kind != "Text":
                fmt = short_date if kind == "Date" else short_number
                painter.drawText(low, Qt.AlignLeft | Qt.AlignVCenter,
                                 fmt(st["min"]))
                painter.drawText(low, Qt.AlignRight | Qt.AlignVCenter,
                                 fmt(st["max"]))
            elif st.get("top"):
                each = {c for _v, c in st["top"]}
                if len(each) == 1:
                    painter.drawText(low, Qt.AlignLeft | Qt.AlignVCenter,
                                     f"{next(iter(each)):,} each")
        painter.restore()
