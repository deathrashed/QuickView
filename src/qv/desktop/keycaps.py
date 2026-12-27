"""Shortcut hints that leave capture and menu activation to Qt."""
import re

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit

STYLE = """
QLineEdit QFrame#keycaps { background: $surface_alt; border: none; }
QLabel#keycap { background: $bg_alt; color: $text; border: 1px solid $input_border;
    border-radius: 4px; padding: 0 4px; font-size: 11px; font-weight: 600; }
QMenu#optionsMenu QFrame#keycaps { background: transparent; border: none; }
QMenu#optionsMenu QLabel#keycap { background: transparent; color: $muted_fg; border: none;
    padding: 0; font-size: 11px; font-weight: 500; }
"""


def add_keys(layout, sequence):
    text = sequence.toString(QKeySequence.NativeText)
    if text:
        for key in re.split(r"\+(?=.)", text):
            label = QLabel(key)
            label.setTextFormat(Qt.PlainText)
            label.setObjectName("keycap")
            layout.addWidget(label)


class Keycaps(QFrame):
    def __init__(self, parent, sequence, action=None):
        super().__init__(parent)
        self.setObjectName("keycaps")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.action = action
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(4 if action is not None else 3)
        self.set_sequence(sequence)
        parent.installEventFilter(self)

    def set_sequence(self, sequence):
        layout = self.layout()
        while layout.count():
            layout.takeAt(0).widget().setParent(None)
        add_keys(layout, sequence)
        self.place()

    def place(self):
        parent = self.parentWidget()
        if self.action is not None:
            if not hasattr(parent, "actionGeometry"):
                return  # a menu being torn down is only a QWidget to Python
            rect = parent.actionGeometry(self.action)
            self.resize(self.sizeHint())
            self.move(rect.right() - self.width() - 10, rect.y() + (rect.height() - self.height()) // 2)
        else:
            rect = parent.rect().adjusted(4, 2, -4, -2)
            self.setGeometry(rect)
            self.setVisible(bool(self.layout().count()) and not parent.parentWidget().hasFocus()
                            and self.sizeHint().width() <= rect.width())

    def eventFilter(self, obj, event):
        if self.action is not None and event.type() == QEvent.Paint:
            # A scrolling menu moves action rectangles without resizing.
            self.place()
        elif event.type() in (QEvent.Show, QEvent.Resize, QEvent.FocusIn, QEvent.FocusOut):
            self.place()
        return False


def decorate_editor(editor):
    caps = Keycaps(editor.findChild(QLineEdit), editor.keySequence())
    editor.installEventFilter(caps)
    editor.keySequenceChanged.connect(caps.set_sequence)


def decorate_menu(menu):
    menu.setObjectName("optionsMenu")
    width = 0
    for action in menu.actions():
        if not action.shortcut().isEmpty():
            action.setShortcutVisibleInContextMenu(False)
            caps = Keycaps(menu, action.shortcut(), action)
            width = max(width, caps.sizeHint().width())
    menu.setStyleSheet("QMenu#optionsMenu { menu-scrollable: 1; }"
                       f"QMenu#optionsMenu::item {{ padding-right: {width + 24}px; }}")
