"""Small, palette-driven controls shared by preview pages and dialogs."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from qv.desktop import theme
from qv.preview import action_ui


class Button(action_ui.FramedButton):
    def __init__(self, label="", *, variant="secondary", size="md", icon=None, colours=None,
                 checkable=False, object_name=None, tooltip=None, radius=None):
        colours = colours or theme.QUICKLOOK
        super().__init__(label.replace("&", "&&"), variant=variant, checkable=checkable,
                         objectName=object_name or "", autoDefault=False,
                         radius=int(colours["radius_btn"].removesuffix("px")) if radius is None else radius)
        self.setProperty("qvSize", size)
        self.setAccessibleName(label or tooltip or (icon.replace("-", " ").title() if isinstance(icon, str) else ""))
        if tooltip:
            self.setToolTip(tooltip)
            self.setAccessibleDescription(tooltip)
        if radius is not None:
            theme.set_theme_style(self, f"QPushButton {{ border-radius: {int(radius)}px; }}", colours)
        if icon:
            if isinstance(icon, str):
                self.set_theme_icon(icon, colours)
            else:
                self.setIcon(icon)
            pixels = {"xs": 12, "sm": 14}.get(size, 16)
            self.setIconSize(QSize(pixels, pixels))
        if size == "icon":
            self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)


class Badge(QLabel):
    def __init__(self, text, *, tone="muted", object_name=None):
        super().__init__(text, objectName=object_name or "", textFormat=Qt.PlainText)
        self.setProperty("qvRole", "badge")
        self.setProperty("tone", tone)
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)


class Card(QFrame):
    def __init__(self, parent=None, *, padding=12, spacing=8):
        super().__init__(parent)
        self.setProperty("qvRole", "card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(padding, padding, padding, padding)
        layout.setSpacing(spacing)


def _message(layout, title, detail, *, centered=False):
    for text, role in ((title, "messageTitle"), (detail, "messageDetail")):
        if text:
            label = QLabel(text, textFormat=Qt.PlainText, wordWrap=True)
            label.setProperty("qvRole", role)
            if centered:
                label.setAlignment(Qt.AlignCenter)
            layout.addWidget(label)


def _action(action):
    if isinstance(action, QWidget):
        return action
    label, callback = action
    button = Button(label, variant="outline", size="sm")
    button.clicked.connect(lambda: callback())
    return button


class Alert(QFrame):
    def __init__(self, text, *, tone="info", detail=None, action=None, dismissible=False, colours=None):
        super().__init__()
        self.setProperty("qvRole", "alert")
        self.setProperty("tone", tone)
        self.setAccessibleName(text)
        self.setAccessibleDescription(detail or "")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(8)
        self.symbol = QLabel()
        self.refresh_icon(colours or theme.QUICKLOOK)
        row.addWidget(self.symbol)
        column = QVBoxLayout()
        column.setSpacing(3)
        _message(column, text, detail)
        row.addLayout(column, 1)
        if action:
            row.addWidget(_action(action))
        if dismissible:
            dismiss = Button(variant="ghost", size="icon", icon="x", tooltip="Dismiss", colours=colours)
            dismiss.clicked.connect(self.hide)
            row.addWidget(dismiss)

    def refresh_icon(self, colours):
        name, ink = {"warn": ("circle-alert", "warn"), "error": ("circle-alert", "danger"),
                     "success": ("circle-check", "ok")}.get(self.property("tone"), ("info", "info"))
        self.symbol.setPixmap(theme.icon(name, colours[ink]).pixmap(18))


class EmptyState(QFrame):
    def __init__(self, title, *, description=None, icon_name="file", action=None, colours=None):
        super().__init__()
        self.setProperty("qvRole", "emptyState")
        self.setAccessibleName(title)
        self.setAccessibleDescription(description or "")
        column = QVBoxLayout(self)
        column.setContentsMargins(32, 28, 32, 28)
        column.setSpacing(0)
        column.addStretch(1)
        inner = QVBoxLayout()
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(10)
        self.icon_name = "file-text" if icon_name == "file" else icon_name
        if self.icon_name:
            self.symbol = QLabel()
            self.symbol.setProperty("qvRole", "emptyIcon")
            self.symbol.setFixedSize(40, 40)
            self.symbol.setAlignment(Qt.AlignCenter)
            self.refresh_icon(colours or theme.QUICKLOOK)
            inner.addWidget(self.symbol, 0, Qt.AlignHCenter)
            inner.addSpacing(6)
        _message(inner, title, description, centered=True)
        if action:
            inner.addSpacing(8)
            btn = _action(action)
            if isinstance(btn, Button):
                btn.setProperty("qvSize", "md")
                btn.setMinimumWidth(84)
            inner.addWidget(btn, 0, Qt.AlignHCenter)
        holder = QWidget()
        holder.setMinimumWidth(320)
        holder.setMaximumWidth(420)
        holder.setLayout(inner)
        column.addWidget(holder, 0, Qt.AlignHCenter)
        column.addStretch(1)

    def refresh_icon(self, colours):
        if self.icon_name:
            self.symbol.setPixmap(theme.icon(self.icon_name, colours["muted_fg"]).pixmap(18))
