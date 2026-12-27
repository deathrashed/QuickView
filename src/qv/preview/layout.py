"""Panel and inspector geometry within the full-screen preview overlay."""

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QWidget

from qv.desktop import theme

COLOURS = {
    "image": theme.AMBER,
    "svg": theme.TURBO,
    "anim": theme.GOLD,
    "video": theme.BLAZE,
    "audio": theme.SCARLET,
    "pdf": theme.GRENADIER,
    "archive": theme.ORANGE,
    "folder": theme.AMBER,
    "text": theme.TURBO,
    "markdown": theme.GOLD,
    "json": theme.ORANGE,
    "csv": theme.BLAZE,
    "sheets": theme.AMBER,
    "epub": theme.TABASCO,
    "office": theme.ORANGE,
}


def format_icon(kind, colours):
    name = {
        "image": "image",
        "anim": "image",
        "svg": "image",
        "audio": "music",
        "video": "activity",
        "folder": "folder",
        "archive": "layers",
        "text": "code-xml",
        "json": "blocks",
        "csv": "blocks",
        "sheets": "blocks",
        "html": "code-xml",
        "compare": "files",
    }.get(kind, "file-text")
    return theme.icon(name, theme.readable(colours["accent"], colours))


def palette(window, values):
    accent = values["accent"]
    if values["format_accents"] == "on":
        accent = COLOURS.get(getattr(window, "current_kind", None), accent)
    from PySide6.QtWidgets import QApplication

    colours = theme.load(window.theme_name, getattr(window, "_desktop_palette", QApplication.palette)(), accent, preview=True)
    if values["format_accents"] == "on" and window.theme_name == "quicklook":
        for key in ("sel_tree", "sel_table", "sel_text", "slider_handle", "ring"):
            colours[key] = theme.QUICKLOOK[key]
    if values["high_contrast"] == "on":
        theme.contrast(colours)
    return colours


class PanelGrip(QWidget):
    def __init__(self, window):
        super().__init__(window.panel)
        self.owner = window
        self.setFixedSize(16, 16)
        self.setCursor(Qt.SizeFDiagCursor)
        self.setAccessibleName("Resize Preview")
        self.setToolTip("Drag to resize the preview")
        window.panel.installEventFilter(self)
        self.origin = None

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Resize, QEvent.Show):
            self.move(obj.width() - 19, obj.height() - 19)
            self.raise_()
        return False

    def paintEvent(self, event):
        p = QPainter(self)
        p.setPen(QColor(self.owner.theme["text_muted"]))
        for i in (4, 8, 12):
            p.drawLine(i, 14, 14, i)
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.origin = event.globalPosition().toPoint()
            self.size_at_start = self.owner._panel_size
            self.owner._panel_pos = self.owner.panel.pos()

    def mouseMoveEvent(self, event):
        if self.origin is None or not event.buttons() & Qt.LeftButton:
            return
        owner = self.owner
        delta = event.globalPosition().toPoint() - self.origin
        size = self.size_at_start + QSize(delta.x(), delta.y())
        owner._panel_size = size.expandedTo(QSize(528, 416)).boundedTo(owner.size())
        owner._place_panel()
        owner._lock_panel_size = True
        if owner._applied_settings["remember_layout"] == "on":
            owner._panel_sizes[owner.current_kind] = owner._panel_size

    def mouseReleaseEvent(self, event):
        self.origin = None


class Divider(QFrame):
    def __init__(self, shell):
        super().__init__()
        self.shell = shell
        self.setObjectName("inspectorDivider")
        self.setFixedWidth(5)
        self.setCursor(Qt.SplitHCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName("Inspector Width")
        self.setToolTip("Drag or use Left and Right to resize. Double-click or press Home to reset.")
        shell.side_resized.connect(self.describe)
        self.start = None

    def describe(self, width):
        self.setAccessibleDescription(f"{width} pixels. {self.toolTip()}")

    def showEvent(self, event):
        self.describe(self.shell.side_width)
        super().showEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        ink = "on_active" if self.hasFocus() or self.underMouse() else "text_muted"
        with QPainter(self) as painter:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.shell.theme[ink]))
            painter.drawRoundedRect(1, self.height() // 2 - 13, 3, 26, 1.5, 1.5)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.start = e.globalPosition().x() + self.shell.side_width

    def mouseDoubleClickEvent(self, e):
        self.start = None
        self.shell.set_side_width(self.shell.initial_width)

    def mouseMoveEvent(self, e):
        if self.start is not None and e.buttons() & Qt.LeftButton:
            self.shell.set_side_width(round(self.start - e.globalPosition().x()))

    def event(self, e):
        if e.type() in (QEvent.ShortcutOverride, QEvent.KeyPress) and e.key() in (
            Qt.Key_Left,
            Qt.Key_Right,
            Qt.Key_Home,
        ):
            e.accept()
            if e.type() == QEvent.KeyPress:
                width = self.shell.initial_width if e.key() == Qt.Key_Home else (
                    self.shell.side_width + (12 if e.key() == Qt.Key_Left else -12))
                self.shell.set_side_width(width)
            return True
        return super().event(e)


class BusyIndicator(QWidget):
    def __init__(self, colours):
        super().__init__(objectName="busyIndicator")
        self.setAccessibleName("Loading")
        self.setFixedSize(18, 18)
        self.pen = QPen(QColor(colours["ring"]), 2, Qt.SolidLine, Qt.RoundCap)
        self.angle = 0
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self.advance)

    def showEvent(self, event):
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()

    def advance(self):
        self.angle = (self.angle - 16) % 360
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(self.pen)
            painter.drawArc(self.rect().adjusted(2, 2, -2, -2), self.angle * 16, 260 * 16)


class LoadingRows(QWidget):
    """Leave fast previews alone and keep the remaining work visible on slow ones."""

    def __init__(self, colours):
        super().__init__()
        self.setObjectName("loadingRows")
        self.colour = QColor(colours["line"])
        self.setFixedHeight(72)
        self.hide()
        timer = QTimer(self, singleShot=True)
        timer.timeout.connect(self.show)
        timer.start(180)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self.colour)
        for i, width in enumerate((0.82, 0.68, 1.0)):
            painter.drawRoundedRect(0, i * 24 + 3, 18, 18, 4, 4)
            painter.drawRoundedRect(26, i * 24 + 7, round((self.width() - 26) * width), 10, 4, 4)


class Transition(QWidget):
    """Fade a bounded snapshot over a freshly selected view."""

    def __init__(self, parent, old, duration):
        for fading in parent.findChildren(Transition, options=Qt.FindDirectChildrenOnly):
            fading.fade.stop()
            fading.hide()
            fading.deleteLater()
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        area = old.geometry()
        if parent.status.isVisible():
            area = area.united(parent.status.geometry())
        self.setGeometry(area)
        self.pix = parent.grab(area)
        self.fade = QVariantAnimation(self)
        self.fade.setDuration(duration)
        self.fade.setStartValue(1.0)
        self.fade.setEndValue(0.0)
        self.fade.valueChanged.connect(self.update_frame)
        self.fade.finished.connect(self.deleteLater)
        self.show()
        self.fade.start()

    def update_frame(self, _):
        self.raise_()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setOpacity(self.fade.currentValue())
        p.drawPixmap(QPoint(), self.pix)
        p.end()
