"""Sample-only QuickView screens. No daemon, file selection or settings writes."""

import math
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qv.desktop import theme
from qv.preview import views
from qv.preview.layout import format_icon

if __package__:
    from . import playground_audio
else:
    import playground_audio

# Each screen opens on a concrete review task.
SCREENS = {
    "Folder Preview": (
        "folders",
        "folder",
        "Fieldwork",
        (
            "Contents",
            "Project Storage",
            "File Types",
            "View Selector",
            "Filmstrip",
            "Filters",
        ),
    ),
    "Data Preview": ("data", "csv", "Inventory.csv", ("Heatmap", "Area", "Box Plot")),
    "Image Preview": (
        "images",
        "image",
        "Twilight.svg",
        ("Histogram", "Channels", "Palette", "Before & After", "Magnifier", "Zoom"),
    ),
    "Media Preview": (
        "media",
        "audio",
        playground_audio.TRACK,
        ("Cue Points", "Streams", "Spectrogram"),
    ),
    "Archive Preview": (
        "file-rules",
        "archive",
        "Fieldwork.zip",
        ("Compression", "Extraction", "Filters"),
    ),
    "Document Preview": (
        "documents",
        "markdown",
        "Field Notes.md",
        ("Outline", "Reading Tools", "Remote Images"),
    ),
    "Code Preview": ("code", "text", "preview.patch", ("Changes", "Symbols")),
    "Inspector": (
        "performance",
        "folder",
        "Fieldwork",
        ("Storage", "Copy Path", "More Actions"),
    ),
    "Notifications": ("diagnostics", "image", "Twilight.svg", ("Feedback",)),
    "Loading States": (
        "engines",
        "image",
        "Twilight.svg",
        ("Progressive Image", "File List"),
    ),
    "Settings": (
        "appearance",
        "settings",
        "Quick View Settings",
        ("Appearance", "Profiles", "Shortcuts"),
    ),
}
BREAKDOWNS = ("Donut", "Stacked Bar", "Bars", "Stage Bars")
VARIANTS = {
    "Contents": (*BREAKDOWNS, "Expandable"),
    "File Types": ("Bars", "Donut"),
    "Project Storage": ("Bars", "Donut"),
    "Histogram": ("Area", "Lines"),
    "Storage": ("Rings", "Bars"),
    "Compression": ("Rings", "Donut"),
}
FILES = [
    ("Obsidian.flac", "Audio", 1180),
    ("Session.wav", "Audio", 772),
    ("Twilight.svg", "Images", 810),
    ("Orbit.png", "Images", 470),
    ("Field Notes.md", "Documents", 183),
    ("Survey.pdf", "Documents", 261),
    ("Readings.csv", "Data", 260),
    ("Route.json", "Data", 160),
]
ART = theme.ARTWORK.parent / "documentation" / "illustrations" / "Twilight.svg"
A = Qt.AlignCenter


def action(text, fn):
    b = QPushButton(text)
    b.clicked.connect(lambda: fn())
    return b


def row(layout):
    r = QHBoxLayout()
    layout.addLayout(r)
    return r


def animate(widget, duration, callback):
    animation = QVariantAnimation(widget)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.OutCubic)
    animation.valueChanged.connect(callback)
    animation.setDuration(duration)
    return animation


class Breakdown(QWidget):
    """Keep chart and legend in the inspector's actual content width."""

    def __init__(self, screen, rows, style, *, summary=None, on_select=None):
        super().__init__(objectName="breakdown")
        self.screen = screen
        self.rows = rows
        self.style = style
        self.selected = self.hover = -1
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(" · ".join(f"{n} {s}" for n, _, s, _ in rows))
        self.total = (
            100
            if getattr(screen, "study", None) == "Storage"
            else sum(v for _, v, _, _ in rows)
        )
        self.summary = summary
        self.on_select = on_select
        self.line = max(24, self.fontMetrics().height() + 8)
        self.chart = (
            20 if style in ("Stacked Bar", "Bars", "Ranking", "Stage Bars") else 146
        )
        self.setFixedHeight(self.chart + len(rows) * self.line)
        self.regions = []
        self.progress = 1.0
        self.animation = animate(self, screen.duration, self.tick)
        self.replay()

    def tick(self, t):
        self.progress = t
        self.update()

    def replay(self):
        self.animation.stop()
        if self.screen.duration:
            self.tick(0)
            self.animation.start()
        else:
            self.tick(1)

    def mouseMoveEvent(self, e):
        self.hover = next(
            (i for path, i in self.regions if path.contains(e.position())), -1
        )
        self.update()

    def leaveEvent(self, e):
        self.hover = -1
        self.update()

    def mousePressEvent(self, e):
        self.mouseMoveEvent(e)
        self.selected = self.hover if self.hover != self.selected else -1
        if self.on_select and self.hover >= 0:
            self.on_select(self.rows[self.hover][0])
        self.update()

    def event(self, event):
        # Keep the live window's file navigation shortcuts out of the chart.
        if event.type() == QEvent.ShortcutOverride and event.key() in (
            Qt.Key_Up,
            Qt.Key_Down,
            Qt.Key_Escape,
            Qt.Key_Return,
            Qt.Key_Enter,
            Qt.Key_Space,
        ):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Up, Qt.Key_Down):
            self.hover = -1
            if self.selected < 0:
                self.selected = 0 if e.key() == Qt.Key_Down else len(self.rows) - 1
            else:
                self.selected = (
                    self.selected + (1 if e.key() == Qt.Key_Down else -1)
                ) % len(self.rows)
        elif e.key() == Qt.Key_Escape:
            self.selected = -1
        elif (
            self.on_select
            and self.selected >= 0
            and e.key() in (Qt.Key_Enter, Qt.Key_Return, Qt.Key_Space)
        ):
            self.on_select(self.rows[self.selected][0])
        else:
            return super().keyPressEvent(e)
        self.update()

    def paintEvent(self, event):
        c = self.screen.theme
        w = self.width()
        t = self.progress
        active = self.hover if self.hover >= 0 else self.selected
        rings = self.style == "Rings"
        self.regions = []
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            x = 0
            for i, (name, v, shown, color) in enumerate(self.rows):
                share = v / 100 if rings else v / self.total
                y = self.chart + i * self.line
                rect = QRectF(0, y, w, self.line)
                region = QPainterPath()
                region.addRect(rect)
                if i == active:
                    p.fillRect(rect, QColor(c["surface_head"]))
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(color))
                p.drawEllipse(QRectF(4, rect.center().y() - 4, 8, 8))
                p.setPen(QColor(c["text"]))
                value = (
                    shown
                    if rings or active != i or self.style == "Ranking"
                    else f"{share:.1%}"
                )
                p.drawText(
                    rect.adjusted(18, 0, -72, 0),
                    Qt.AlignLeft | Qt.AlignVCenter,
                    p.fontMetrics().elidedText(name, Qt.ElideRight, w - 90),
                )
                p.drawText(
                    rect.adjusted(0, 0, -4, 0), Qt.AlignRight | Qt.AlignVCenter, value
                )
                p.setOpacity(1 if active in (-1, i) else 0.42)
                if self.style in ("Bars", "Ranking"):
                    if self.style == "Ranking":
                        share = v / max(row[1] for row in self.rows)
                    p.fillRect(
                        QRectF(18, y + self.line - 3, (w - 22) * share * t, 3),
                        QColor(color),
                    )
                elif self.style == "Stage Bars":
                    step = (w - 22) / 20
                    for j in range(20):
                        p.fillRect(
                            QRectF(18 + j * step, y + self.line - 4, step - 2, 4),
                            QColor(color if j < share * t * 20 else c["line"]),
                        )
                elif self.style == "Stacked Bar":
                    bar = QRectF(x * w, 4, share * w * t, 9)
                    p.fillRect(bar, QColor(color))
                    region.addRect(bar)
                else:
                    r = 60 - i * 15 if rings else 53
                    box = QRectF(w / 2 - r, 72 - r, r * 2, r * 2)
                    width = 11 if rings else 22
                    if rings:
                        p.setBrush(Qt.NoBrush)
                        p.setPen(QPen(QColor(c["line"]), width))
                        p.drawEllipse(box)
                    start = 90 if rings else 90 - x * 360
                    span = share * t * 360
                    p.setPen(
                        QPen(
                            QColor(color),
                            width,
                            Qt.SolidLine,
                            Qt.RoundCap if rings else Qt.FlatCap,
                        )
                    )
                    p.drawArc(box, int(start * 16), -int(max(0, span - 1) * 16))
                    outer = box.adjusted(-width / 2, -width / 2, width / 2, width / 2)
                    region.arcMoveTo(outer, start)
                    region.arcTo(outer, start, -span)
                    region.arcTo(
                        box.adjusted(width / 2, width / 2, -width / 2, -width / 2),
                        start - span,
                        span,
                    )
                    region.closeSubpath()
                self.regions.append((region, i))
                p.setOpacity(1)
                x += share
            if self.chart > 20:
                label = (
                    self.rows[active][2]
                    if active >= 0
                    else (
                        self.rows[0][2]
                        if rings
                        else self.summary or f"{self.total:,} MB"
                    )
                )
                p.setPen(QColor(c["text"]))
                p.drawText(QRectF(0, 54, w, 36), A, label)
            if self.hasFocus():
                p.setPen(QColor(c["active"]))
                p.drawLine(0, 0, w, 0)


class Artwork(QWidget):
    def __init__(self, screen):
        super().__init__()
        self.screen = screen
        self.setMinimumSize(260, 200)
        self.image = QPixmap(str(ART))
        self.cursor = None
        self.setMouseTracking(True)
        self.position = 45
        self.zoom = 100
        self.progress = 1.0
        self.animation = animate(self, screen.duration, self.tick)
        self.replay()

    def tick(self, t):
        self.progress = t
        self.update()

    def replay(self):
        self.animation.stop()
        if self.screen.duration:
            self.tick(0)
            self.animation.start()
        else:
            self.tick(1)

    def mouseMoveEvent(self, e):
        self.cursor = e.position()
        if e.buttons() & Qt.LeftButton and self.screen.study == "Before & After":
            self.screen.slider.setValue(round(100 * self.cursor.x() / self.width()))
        self.update()

    def mousePressEvent(self, e):
        self.mouseMoveEvent(e)
        if self.screen.study == "Filmstrip":
            self.screen.cycle(1 if e.position().x() > self.width() / 2 else -1)

    def leaveEvent(self, e):
        self.cursor = None
        self.update()

    def paintEvent(self, e):
        s = self.screen
        w, h = self.width(), self.height()
        t = self.progress
        with QPainter(self) as p:
            p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            if s.study == "Filmstrip":
                side = min(w * 0.48, h * 0.72)
                for offset in (-2, 2, -1, 1, 0):
                    j = (s.index + offset) % 5
                    d = offset + s.direction * (1 - t)
                    z = side * (1 - 0.14 * abs(d))
                    p.save()
                    p.translate(w / 2 + d * side * 0.72 - z / 2, (h - z) / 2)
                    p.shear(0, 0.09 * d)
                    tile = QRectF(0, 0, z, z)
                    p.drawPixmap(tile, self.image, QRectF(j * 45, 0, 600, 600))
                    color = QColor(list(views.CATEGORY_COLOUR.values())[j])
                    color.setAlpha(94)
                    p.fillRect(tile, color)
                    p.setPen(Qt.white)
                    p.drawText(
                        tile.adjusted(12, 12, -12, -12),
                        Qt.AlignTop | Qt.AlignLeft,
                        s.titles[j].upper(),
                    )
                    p.restore()
                return
            scale = (
                min(w / self.image.width(), h / self.image.height()) * self.zoom / 100
            )
            a, b = self.image.width() * scale, self.image.height() * scale
            target = QRectF((w - a) / 2, (h - b) / 2, a, b)
            if s.study == "Progressive Image" and t < 1:
                if not s.proposed:
                    p.drawText(self.rect(), A, "Loading…")
                    return
                p.drawPixmap(target, self.image.scaledToWidth(24), QRectF(0, 0, 24, 18))
                p.setOpacity(t)
            p.drawPixmap(target, self.image, QRectF(self.image.rect()))
            if s.study == "Before & After":
                cut = w * self.position / 100 if s.proposed else 0
                p.setClipRect(QRectF(cut, 0, w, h))
                p.fillRect(target, QColor(40, 120, 210, 102))
                p.setClipping(False)
                if s.proposed:
                    p.fillRect(QRectF(cut - 1, 0, 2, h), Qt.white)
                    p.setBrush(Qt.white)
                    p.setPen(Qt.NoPen)
                    p.drawEllipse(QRectF(cut - 14, h / 2 - 14, 28, 28))
                    p.setPen(Qt.black)
                    p.drawText(QRectF(cut - 14, h / 2 - 14, 28, 28), A, "↔")
            if (
                s.study == "Magnifier"
                and s.proposed
                and self.cursor
                and target.contains(self.cursor)
            ):
                lens = QPainterPath()
                lens.addEllipse(self.cursor, 72, 72)
                p.setClipPath(lens)
                p.translate(self.cursor)
                p.scale(2.5, 2.5)
                p.translate(-self.cursor)
                p.drawPixmap(target, self.image, QRectF(self.image.rect()))
                p.resetTransform()
                p.setClipping(False)
                p.setPen(QPen(Qt.white, 2))
                p.drawPath(lens)


class Histogram(QWidget):
    def __init__(self, screen, image):
        super().__init__()
        self.setFixedHeight(152)
        self.screen = screen
        self.setMouseTracking(True)
        self.cursor = None
        self.channels = [[0] * 64 for _ in range(3)]
        for y in range(image.height()):
            for x in range(image.width()):
                for data, val in zip(
                    self.channels, image.pixelColor(x, y).getRgb()[:3]
                ):
                    data[val // 4] += 1
        self.enabled = [True] * 3

    def mouseMoveEvent(self, e):
        self.cursor = min(63, int(64 * e.position().x() / self.width()))
        self.update()

    def leaveEvent(self, e):
        self.cursor = None
        self.update()

    def paintEvent(self, e):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            w = self.width()
            for i, (data, color) in enumerate(
                zip(self.channels, ("#ee6574", "#42bb87", "#7699ff"))
            ):
                if not self.enabled[i]:
                    continue
                path = QPainterPath()
                path.moveTo(0, 124)
                for j, v in enumerate(data):
                    path.lineTo(w * j / 63, 124 - 118 * v / max(data))
                p.setPen(QPen(QColor(color), 1.5))
                p.drawPath(path)
                path.lineTo(w, 124)
                if getattr(self.screen, "variant", "") != "Lines":
                    p.fillPath(path, QColor("#38" + color[1:]))
            if self.cursor is not None:
                j = self.cursor
                p.setPen(QColor(self.screen.theme["text"]))
                p.drawLine(w * j // 63, 0, w * j // 63, 124)
                p.drawText(
                    0,
                    126,
                    w,
                    24,
                    A,
                    f"{4 * j}–{4 * j + 3}   "
                    + "  ".join(
                        f"{k} {d[j]}"
                        for k, d, on in zip("RGB", self.channels, self.enabled)
                        if on
                    ),
                )


def add_histogram(side, hist):
    side._add(hist)
    box = QWidget()
    box.setStyleSheet(f"""QPushButton {{min-width:0;padding:4px;background:{side.theme["btn"]};color:{side.theme["text"]};border-radius:5px}}
    QPushButton:checked {{background:{side.theme["accent"]};color:{side.theme["accent_text"]}}}
    QPushButton:focus {{border:1px solid {side.theme["text"]}}}""")
    r = QHBoxLayout(box)
    r.setContentsMargins(0, 0, 0, 0)

    def toggle(j, on):
        hist.enabled[j] = on
        hist.update()

    for i, name in enumerate(("Red", "Green", "Blue")):
        b = QPushButton(name, checkable=True, checked=True)
        b.toggled.connect(lambda on, j=i: toggle(j, on))
        r.addWidget(b)
    side._add(box)


class Surface(views.Shell):
    def __init__(self, lab, screen, study, variant, proposed, elastic):
        self.lab = lab
        self.study = study
        self.variant = variant
        self.proposed = proposed
        self.elastic = elastic
        _, self.kind, self.filename, _ = SCREENS[screen]
        self.index = self.direction = 0
        self.titles = ["Orbit", "Low Tide", "Afterglow", "Rift", "Monolith"]
        self.duration_ms = (
            lab.settings["Duration"]
            if lab.settings["Motion"] not in ("Off", "Reduced")
            else 0
        )
        modes = ()
        if self.kind in ("folder", "archive"):
            modes = ("List", "Grid", "Tree")
        elif self.kind == "audio":
            modes = playground_audio.MODES
        elif screen == "Code Preview":
            modes = ("Changes", "Source")
        c = lab.colours.copy()
        c["radius_btn"] = f"{min(12, lab.settings['Radius'])}px"
        super().__init__(
            c,
            format_icon(self.kind, c),
            modes,
            preferences={
                "animation_ms": self.duration_ms,
                "ui_scale": round(lab.settings["Text size"] * 100 / 13),
            },
        )
        self.setObjectName("sample")
        self.setStyleSheet(
            self.styleSheet()
            + f"""
        #sample {{background:{c["bg"]};}}
        QTreeWidget::item {{padding:4px 0;}}
        #inspBody QPushButton {{min-width:0;padding-left:4px;padding-right:4px;}}
        QPushButton:checked {{background:{c["sel_tree"]};color:{c["accent_text"]}}}
        QListWidget,QTreeWidget,QPlainTextEdit {{background:{c["bg"]};color:{c["text"]};border:none;}}
        QHeaderView::section {{background:{c["bg_alt"]};color:{c["text_muted"]};padding:6px;border:none;}}
        #floating {{background:{c["surface"]};border:1px solid {c["line"]};border-radius:12px;}}
        """
        )
        self.inspector._lay.setSpacing(max(3, lab.settings["Spacing"] - 2))
        self.stage = QWidget()
        self.main = QVBoxLayout(self.stage)
        self.main.setContentsMargins(12, 10, 12, 10)
        self.main.setSpacing(lab.settings["Spacing"])
        self.set_body(self.stage)
        self.bar.set_stats([("Name", self.filename), ("Format", self.kind.upper())])
        self.status.show()
        self.status.set_parts(["Samples", self.filename])
        self.side = self.inspector
        if (
            screen in ("Folder Preview", "Archive Preview", "Inspector")
            or study == "File List"
        ):
            self.files()
        elif self.kind == "audio":
            playground_audio.audio(self, ART)
        elif screen == "Data Preview":
            self.inventory()
        elif screen == "Document Preview":
            self.document()
        elif screen == "Code Preview":
            self.code()
        elif screen == "Settings":
            self.settings_panel()
        else:
            self.artwork()
        if screen != "Settings":
            self.path()
        if proposed and study in (
            "Changes",
            "Profiles",
            "Shortcuts",
            "Appearance",
            "Outline",
        ):
            self.fade = QGraphicsOpacityEffect(self.stage)
            self.stage.setGraphicsEffect(self.fade)
            self.transition = animate(self, self.duration, self.fade.setOpacity)
            self.replay()

    def hint(self):
        if self.kind == "csv":
            return "Select a chart value or drag across the sidebar to jump to the matching file."
        return {
            "Contents": "Hover or select a category to see its share. Try the other chart variants.",
            "View Selector": "Switch between List, Grid and Tree to compare the animated selection.",
            "Filmstrip": "Click either side of the artwork or use Previous and Next.",
            "Filters": "Select multiple types, then search within the matching files.",
            "Channels": "Isolate RGB channels and hover to inspect intensity bins.",
            "Histogram": "Hover to read pixel counts from a sampled copy of Twilight.",
            "Palette": "Click a swatch to copy its hex colour.",
            "Before & After": "Drag across the image to compare the cooler edit against the original.",
            "Magnifier": "Move over the artwork to inspect it at 2.5×.",
            "Zoom": "Drag the elastic zoom slider. Tune its response under Style.",
            "Extraction": "Simulate extraction to compare progress against compression savings.",
            "Storage": "Compare independent usage limits. Select a ring to inspect it.",
            "Copy Path": "Click the copy icon to copy the sample path.",
            "More Actions": "Open the inspector menu and try a simulated action.",
            "Cue Points": "Shift-click the waveform to mark a passage. Name a cue or click its time to seek. Playback is simulated.",
            "Streams": "Inspect the audio stream. Live Preview opens the tagged recording.",
            "Spectrogram": "Click the sample spectrum to seek. Live Preview analyses the recording.",
            "Progressive Image": "Replay to watch the low-resolution preview sharpen.",
            "File List": "Replay to see the placeholders resolve into file rows.",
            "Outline": "Choose a heading in the inspector to highlight it.",
            "Symbols": "Select a symbol in the inspector to highlight its definition.",
            "Reading Tools": "Try the floating reading controls at the bottom of the preview.",
            "Appearance": "Switch between light and dark in the playground only.",
        }.get(self.study, "Compare Current and Proposed using the same sample data.")

    def replay(self):
        if self.study == "File List":
            self.load_files()
        for widget in self.findChildren(QWidget):
            if isinstance(widget, (Artwork, Breakdown)):
                widget.replay()
        if hasattr(self, "transition"):
            self.transition.stop()
            if self.duration:
                self.transition.start()
            else:
                self.fade.setOpacity(1)

    def path(self):
        self.side.section("Path")
        path = "/Samples/" + self.filename
        if not self.proposed:
            self.side.field(path, lambda: QApplication.clipboard().setText(path))
            return
        field = QLineEdit(path, readOnly=True)
        field.setCursorPosition(len(path))
        copy = QPushButton()
        copy.setAccessibleName("Copy Path")
        copy.setToolTip("Copy Path")

        def reset():
            copy.setIcon(theme.icon("copy", self.theme["text"]))

        reset()
        timer = QTimer(copy, singleShot=True)
        timer.timeout.connect(reset)

        def copied():
            QApplication.clipboard().setText(path)
            copy.setIcon(theme.icon("circle-check", self.theme["ok"]))
            self.status.set_parts(["Path copied"], [self.filename])
            timer.start(1400)

        copy.clicked.connect(copied)
        self.side._row(field, copy)

    def slider_for(self, label, value):
        slider = self.elastic(self.lab) if self.proposed else QSlider(Qt.Horizontal)
        slider.setAccessibleName(label)
        slider.setRange(0, 100)
        slider.setValue(value)
        return slider

    def files(self):
        side = self.side
        self.bar.set_stats(
            [("Name", self.filename), ("Items", str(len(FILES))), ("Size", "4,096 MB")]
        )
        if self.study == "Filmstrip" and self.proposed:
            self.segmented.hide()
            self.cover = Artwork(self)
            self.main.addWidget(self.cover, 1)
            controls = row(self.main)
            controls.addWidget(action("Previous", lambda: self.cycle(-1)))
            self.caption = QLabel(self.titles[0], alignment=A)
            controls.addWidget(self.caption, 1)
            controls.addWidget(action("Next", lambda: self.cycle(1)))
        else:
            self.listing = QTreeWidget()
            self.listing.setHeaderLabels(["Name", "Kind", "Size"])
            self.listing.header().setSectionResizeMode(0, QHeaderView.Stretch)
            for col in (1, 2):
                self.listing.header().setSectionResizeMode(
                    col, QHeaderView.ResizeToContents
                )
            self.grid = QListWidget()
            self.grid.setViewMode(QListWidget.IconMode)
            self.grid.setResizeMode(QListWidget.Adjust)
            self.grid.setMovement(QListWidget.Static)
            self.grid.setIconSize(QSize(58, 58))
            self.grid.setGridSize(QSize(148, 102))
            self.grid.hide()
            self.query = QLineEdit(self, placeholderText="Search Files")
            self.query.hide()
            self.filters = {}
            self.single = QComboBox(self)
            self.single.hide()
            kinds = list(dict.fromkeys(k for _, k, _ in FILES))
            self.single.addItems(["All Types", *kinds])
            if self.study == "Filters":
                self.main.addWidget(self.query)
                self.query.show()
                self.query.textChanged.connect(self.populate)
                if self.proposed:
                    chips = row(self.main)
                    for kind in kinds:
                        tag = QPushButton(kind, checkable=True)
                        self.filters[kind] = tag
                        tag.toggled.connect(
                            lambda on, k=kind, b=tag: b.setText(k + "  ×" if on else k)
                        )
                        tag.toggled.connect(self.populate)
                        chips.addWidget(tag)
                    clear = action(
                        "Clear",
                        lambda: [b.setChecked(False) for b in self.filters.values()],
                    )
                    chips.addWidget(clear)
                else:
                    self.main.addWidget(self.single)
                    self.single.show()
                    self.single.currentIndexChanged.connect(self.populate)
            self.main.addWidget(self.listing, 1)
            self.main.addWidget(self.grid, 1)
            self.mode_changed.connect(self.populate)
            self.populate()
            if self.study == "File List":
                self.loading = QLabel("Loading…", alignment=A)
                self.main.addWidget(self.loading)
                self.timer = QTimer(self, singleShot=True)
                self.timer.timeout.connect(self.loaded)
                self.load_files()
        if self.study == "Storage":
            side.section("Storage", "used")
            rows = [
                ("Disk", 68, "68%", "#679cea"),
                ("Preview Cache", 43, "43%", "#55c5a1"),
                ("Memory", 32, "32%", "#ef9e78"),
            ]
            if self.proposed:
                side._add(Breakdown(self, rows, self.variant))
            side.kv("Disk", "254 of 374 GB")
            side.kv("Preview Cache", "86 of 200 MB")
            side.kv("Memory", "5.1 of 16 GB")
        elif self.kind == "archive":
            side.section("Archive")
            if self.proposed:
                if self.variant == "Donut":
                    rows = [
                        ("Packed", 1024, "1,024 MB", "#7b8cf0"),
                        ("Saved", 3072, "3,072 MB", "#5ec4b6"),
                    ]
                else:
                    rows = [("Space Saved", 75, "75%", "#5ec4b6")]
                    if self.study == "Extraction":
                        rows.append(("Extracted", 0, "0%", "#7b8cf0"))
                self.chart = Breakdown(self, rows, self.variant or "Rings")
                side._add(self.chart)
            for name, val in (
                ("Packed", "1,024 MB"),
                ("Expanded", "4,096 MB"),
                ("Ratio", "4 : 1"),
                ("Saved", "75%"),
            ):
                side.kv(name, val)
            if self.study == "Extraction":
                self.extract = action("Simulate Extraction", self.extraction)
                side._add(self.extract)
        else:
            title = (
                self.study
                if self.study in ("Project Storage", "File Types")
                else "Contents"
            )
            side.section(title, "by size")
            if title == "Project Storage":
                rows = [
                    ("Recordings", 1952, "1,952 MB", "#d9b44a"),
                    ("Artwork", 1280, "1,280 MB", "#7b8cf0"),
                    ("Research", 864, "864 MB", "#5ec4b6"),
                ]
            elif title == "File Types":
                rows = [
                    (Path(n).suffix, v, f"{v:,} MB", views.CATEGORY_COLOUR[k])
                    for n, k, v in sorted(FILES, key=lambda f: -f[2])
                ]
            else:
                rows = []
                for kind in dict.fromkeys(k for _, k, _ in FILES):
                    size = sum(v for _, k, v in FILES if k == kind)
                    rows.append(
                        (kind, size, f"{size:,} MB", views.CATEGORY_COLOUR[kind])
                    )
            if self.proposed and self.variant:
                chart = Breakdown(self, rows, self.variant)
                if self.variant == "Expandable":
                    compact = views.StackBar(
                        [(v, c) for _, v, _, c in rows], self.theme["line"]
                    )
                    side._add(compact)
                    expand = QPushButton("Show Breakdown", checkable=True)
                    expand.toggled.connect(chart.setVisible)
                    expand.toggled.connect(compact.setHidden)
                    expand.toggled.connect(
                        lambda on: expand.setText(
                            "Hide Breakdown" if on else "Show Breakdown"
                        )
                    )
                    expand.toggled.connect(chart.replay)
                    side._add(expand)
                    chart.hide()
                side._add(chart)
            else:
                side.stack(rows)
            if self.study == "More Actions":
                self.more_actions()
            side.section("Largest", "files only")
            side.items(
                [
                    (theme.icon("file-text", self.theme["text"]), n, f"{v:,} MB", None)
                    for n, k, v in sorted(FILES, key=lambda f: -f[2])[:3]
                ]
            )

    def populate(self):
        tree = self.current_mode == "Tree"
        grid = self.current_mode == "Grid"
        self.listing.setHidden(grid)
        self.grid.setVisible(grid)
        self.listing.clear()
        self.grid.clear()
        self.listing.setRootIsDecorated(tree)
        groups = {}
        chosen = [k for k, b in self.filters.items() if b.isChecked()]
        count = total = 0
        for n, k, v in FILES:
            if self.query.text().casefold() not in n.casefold() or (
                chosen and k not in chosen
            ):
                continue
            if (
                not self.filters
                and self.single.currentIndex() > 0
                and self.single.currentText() != k
            ):
                continue
            count += 1
            total += v
            icon = theme.icon(
                {
                    "Audio": "music",
                    "Images": "image",
                    "Documents": "file-text",
                    "Data": "layers",
                }[k],
                views.CATEGORY_COLOUR[k],
            )
            if tree and k not in groups:
                groups[k] = QTreeWidgetItem(self.listing, [k])
                groups[k].setIcon(0, theme.icon("folder", self.theme["active"]))
            item = QTreeWidgetItem(groups.get(k, self.listing), [n, k, f"{v:,} MB"])
            item.setIcon(0, icon)
            item.setTextAlignment(2, Qt.AlignRight | Qt.AlignVCenter)
            QListWidgetItem(icon, n, self.grid)
        self.listing.expandAll()
        self.status.set_parts([f"{count} items"], [f"{total:,} MB in view"])

    def cycle(self, d):
        self.direction = d
        self.index = (self.index + d) % len(self.titles)
        self.caption.setText(self.titles[self.index])
        self.cover.replay()

    def load_files(self):
        self.listing.hide()
        self.loading.show()
        if self.proposed:
            self.loading.setText(
                "<br><br>".join("▬" * n for n in (12, 7, 15, 10, 13, 8))
            )
            self.loading.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            self.loading.setStyleSheet("color:" + self.theme["line"])
        if self.proposed and self.duration:
            effect = QGraphicsOpacityEffect(self.loading)
            self.loading.setGraphicsEffect(effect)
            self.pulse = animate(
                effect,
                self.duration * 3,
                lambda t: effect.setOpacity(
                    0.45 + 0.5 * math.sin(2 * math.pi * t) ** 2
                ),
            )
            self.pulse.start()
        self.timer.start(max(500, self.duration * 3))

    def loaded(self):
        self.loading.hide()
        self.listing.show()

    def extraction(self):
        self.extract.setEnabled(False)

        def tick(t):
            pct = round(t * 100)
            self.status.set_parts(["Sample extraction"], [f"{pct}%"])
            if self.proposed:
                self.chart.rows[1] = ("Extracted", pct, f"{pct}%", "#7b8cf0")
                self.chart.update()
            if t == 1:
                self.extract.setEnabled(True)

        self.progress = animate(self.extract, self.duration * 6, tick)
        if self.duration:
            self.progress.start()
        else:
            tick(1)

    def more_actions(self):
        self.side.section("Actions")
        toggle = QPushButton("More Actions", checkable=True)
        self.side._add(toggle)
        menu = QFrame(objectName="floating")
        v = QVBoxLayout(menu)

        def select(name):
            self.status.set_parts(["Simulated action"], [name])
            toggle.setChecked(False)

        for name in ("Open With", "Show Location", "Copy File"):
            v.addWidget(action(name, lambda n=name: select(n)))
        self.side._add(menu)
        menu.setMaximumHeight(0)
        anim = animate(
            menu,
            self.duration if self.proposed else 0,
            lambda t: menu.setMaximumHeight(round(menu.sizeHint().height() * t)),
        )

        def toggle_menu(on):
            if not self.proposed or not self.duration:
                menu.setMaximumHeight(menu.sizeHint().height() if on else 0)
            else:
                anim.setDirection(
                    anim.Direction.Forward if on else anim.Direction.Backward
                )
                anim.start()

        toggle.toggled.connect(toggle_menu)

    def inventory(self):
        from qv.preview.data_views import ColumnTrace, SeriesChart

        table = QTableWidget(len(FILES), 3, accessibleName="File Inventory")
        table.setHorizontalHeaderLabels(["File", "Type", "Size (MB)"])
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        table.setShowGrid(False)
        table.setStyleSheet(f"""
            QTableWidget {{background:{self.theme["bg"]}; alternate-background-color:{self.theme["bg_alt"]};
                border:none; selection-background-color:{self.theme["sel_tree"]}; selection-color:{self.theme["text"]}}}
            QTableWidget::item {{padding:0 8px}}
        """)
        table.setAlternatingRowColors(True)
        for i, file in enumerate(FILES):
            for j, value in enumerate(file):
                cell = QTableWidgetItem(str(value))
                if j == 2:
                    cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                table.setItem(i, j, cell)
        table.setCurrentCell(0, 2)
        self.bar.set_stats(
            [("Name", self.filename), ("Rows", str(len(FILES))), ("Columns", "3")]
        )
        self.side.section("Selection")
        name = self.side._add(views.FitLabel(""))
        size = self.side._add(QLabel(objectName="inspBig"))

        def select(i, *_):
            name.setText(FILES[i][0])
            size.setText(f"{FILES[i][2]:,} MB")

        table.currentCellChanged.connect(select)
        select(0)
        if self.proposed:
            self.chart = chart = SeriesChart(table, [False, False, True], self.theme)
            chart.kind.hide()
            chart.kind.setCurrentText(self.study)
            self.main.addWidget(chart, 3)
            self.side.section("Size", "MB")
            self.side._add(ColumnTrace(table, 2, self.theme))
        self.main.addWidget(table, 2)
        self.side.section("Column")
        values = [v for _, _, v in FILES]
        self.side.kv("Minimum", f"{min(values):,} MB")
        self.side.kv("Mean", f"{sum(values) / len(values):,.0f} MB")
        self.side.kv("Maximum", f"{max(values):,} MB")

    def artwork(self):
        art = Artwork(self)
        self.main.addWidget(art, 1)
        side = self.side
        self.bar.set_stats(
            [("Name", self.filename), ("Dimensions", "800 × 600"), ("Format", "SVG")]
        )
        side.section("Image")
        side.kv("Aspect Ratio", "4:3")
        side.kv("Colour Mode", "RGBA")
        if self.study in ("Histogram", "Channels"):
            side.section(self.study, "RGB")
            hist = Histogram(self, art.image.scaledToWidth(120).toImage())
            if self.proposed:
                add_histogram(side, hist)
            else:
                side._add(
                    action(
                        "Show Histogram", lambda: hist.setVisible(not hist.isVisible())
                    )
                )
                self.main.addWidget(hist)
                hist.hide()
        if self.study == "Before & After":
            side.section("Edit Image")
            side.kv("Treatment", "Cool")
            self.slider = self.slider_for("Comparison", 45)
            if self.proposed:

                def compare(v):
                    art.position = v
                    art.update()

                self.slider.valueChanged.connect(compare)
                self.main.addWidget(self.slider)
            else:
                self.slider.deleteLater()
        if self.study == "Zoom":
            zoom = self.slider_for("Zoom", 50)

            def scale(v):
                art.zoom = 50 + v
                self.status.set_parts([self.filename], [f"{art.zoom}%"])
                art.update()

            zoom.valueChanged.connect(scale)
            if self.proposed:
                toolbar = QFrame(objectName="floating")
                tools = QHBoxLayout(toolbar)
                tools.addWidget(action("−", lambda: zoom.setValue(zoom.value() - 10)))
                zoom.setMinimumWidth(170)
                tools.addWidget(zoom)
                tools.addWidget(action("+", lambda: zoom.setValue(zoom.value() + 10)))
                tools.addWidget(action("Fit", lambda: zoom.setValue(50)))
                self.main.addWidget(toolbar, 0, A)
            else:
                self.main.addWidget(zoom)
        side.section("Palette", "click to copy")
        swatches = QWidget()
        colors = QHBoxLayout(swatches)
        colors.setContentsMargins(0, 0, 0, 0)
        colors.setSpacing(5)
        for hexcode in ("#272256", "#70539f", "#dc7e87", "#ffbe77", "#273861"):
            b = QPushButton()
            b.setAccessibleName(hexcode)
            b.setToolTip(hexcode)
            b.setFixedHeight(24)
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            b.setStyleSheet(
                f"background:{hexcode};color:{theme.accent_ink(hexcode)};min-width:0;padding:0"
            )

            def copy(color=hexcode, button=b):
                QApplication.clipboard().setText(color)
                if self.proposed:
                    button.setText("✓")
                    QTimer.singleShot(1100, button, lambda: button.setText(""))
                    self.status.set_parts(["Colour copied"], [color])

            b.clicked.connect(lambda checked=False, fn=copy: fn())
            colors.addWidget(b)
        side._add(swatches)
        if self.study == "Feedback":
            self.toast = QLabel(alignment=A, objectName="floating")
            self.toast.setFixedHeight(38)
            self.toast.setContentsMargins(18, 0, 18, 0)
            self.toast.hide()
            self.main.addWidget(self.toast, 0, A)

            def notify(msg):
                if self.proposed:
                    self.toast.setText(msg)
                    self.toast.setVisible(bool(msg))
                    self.grow = animate(
                        self.toast,
                        self.duration,
                        lambda t: self.toast.setMaximumWidth(round(40 + 240 * t)),
                    )
                    if self.duration:
                        self.grow.start()
                else:
                    self.banner.show_message(msg)
                    self.banner.setVisible(bool(msg))

            r = row(self.main)
            for name, msg in (
                ("Success", "✓   Preview ready"),
                ("Error", "Preview unavailable"),
                ("Dismiss", ""),
            ):
                r.addWidget(action(name, lambda m=msg: notify(m)))
            notify("✓   Preview ready")

    def document(self):
        from PySide6.QtWidgets import QTextBrowser

        doc = QTextBrowser()
        doc.setStyleSheet(
            f"background:{self.theme['bg']};border:none;padding:18px;font-size:16px"
        )
        self.main.addWidget(doc)
        sections = [
            (
                "Field Notes",
                "The sun slipped behind the ridge at 19:42. The inlet was still, apart from a thin line of foam by the rocks.",
            ),
            (
                "Equipment",
                "A 35 mm lens, tripod and field recorder. We left the microphone on the eastern bank.",
            ),
            (
                "Observations",
                "The first calls came from the far shore. By dusk, the reflections had turned violet.",
            ),
            (
                "Next Visit",
                "Return at low tide and photograph the same view from the south trail.",
            ),
        ]
        self.side.section("Outline")
        doc.setHtml(
            "".join(
                f'<h2><a name="{i}"></a>{name}</h2><p>{text}</p>'
                for i, (name, text) in enumerate(sections)
            )
        )

        def jump(i):
            doc.scrollToAnchor(str(i))
            if self.proposed:
                cur = doc.document().find(sections[i][0])
                doc.setTextCursor(cur)

        self.side.symbols(
            [("§", n, "", 0, lambda j=i: jump(j)) for i, (n, _) in enumerate(sections)]
        )
        if self.study == "Remote Images":
            self.banner.show_message("Remote images blocked")
            if self.proposed:
                r = row(self.main)
                for text in ("Keep Blocked", "Allow Once"):
                    r.addWidget(
                        action(
                            text,
                            lambda t=text: self.banner.show_message(
                                t + " · Sample only"
                            ),
                        )
                    )
        if self.study == "Reading Tools":
            host = QFrame(objectName="floating")
            tools = QHBoxLayout(host)
            for label, fn in (
                ("−", doc.zoomOut),
                ("+", doc.zoomIn),
                ("Outline", self.side_btn.click),
            ):
                tools.addWidget(action(label, fn))
            if self.proposed:
                self.main.addWidget(host, 0, A)
            else:
                self.side.section("Reading")
                self.side._add(host)

    def code(self):
        code = QPlainTextEdit(readOnly=True)
        self.main.addWidget(code)
        self.side.section("Symbols")
        lines = [
            "def preview(path):",
            "-    return read(path)",
            "+    image = decode(path)",
            "+    return render(image)",
            "",
            "def render(image):",
            "     return image.scaled(800, 600)",
        ]

        def display(mode):
            code.setPlainText(
                "\n".join(lines)
                if mode == "Changes"
                else "\n".join(
                    l.removeprefix("+") for l in lines if not l.startswith("-")
                )
            )
            if mode == "Changes" and self.proposed:
                from PySide6.QtGui import QTextCursor, QTextFormat
                from PySide6.QtWidgets import QTextEdit

                highlights = []
                for i, line in enumerate(lines):
                    if line.startswith(("+", "-")):
                        mark = QTextEdit.ExtraSelection()
                        mark.cursor = QTextCursor(code.document().findBlockByNumber(i))
                        mark.format.setProperty(QTextFormat.FullWidthSelection, True)
                        mark.format.setBackground(
                            QColor("#4047c598" if line.startswith("+") else "#40ed6471")
                        )
                        highlights.append(mark)
                code.setExtraSelections(highlights)

        self.mode_changed.connect(display)
        display("Changes")

        def locate(n):
            code.setTextCursor(code.document().find("def " + n))

        self.side.symbols(
            [
                ("f", n, "", 0, lambda name=n: locate(name))
                for n in ("preview", "render")
            ]
        )
        if self.proposed:
            self.side.section("Changes")
            self.side.bars([("Added", 2), ("Removed", 1)])

    def settings_panel(self):
        self.main.addWidget(QLabel(self.study, objectName="heading"))
        self.side.section("Preview")
        if self.study == "Appearance":
            self.side.kv("Theme", self.lab.settings["Theme"])
            self.side.kv("Accent", self.lab.settings["Accent"])
            if self.proposed:
                switch = QPushButton(
                    "☀   Light" if self.lab.settings["Theme"] == "Dark" else "☾   Dark"
                )
                switch.clicked.connect(self.lab.theme)
                self.main.addWidget(switch, 0, A)
                sample = QFrame(objectName="floating")
                demo = QVBoxLayout(sample)
                demo.addWidget(QLabel("Test Preview", objectName="section"))
                demo.addWidget(QLabel("Twilight.svg   ·   800 × 600"))
                demo.addWidget(Artwork(self), 1)
                self.main.addWidget(sample, 1)
            else:
                combo = QComboBox()
                combo.addItems(["Dark", "Light"])
                combo.setCurrentText(self.lab.settings["Theme"])
                combo.textActivated.connect(self.lab.fields["Theme"].setCurrentText)
                self.main.addWidget(combo)
        elif self.study == "Shortcuts":
            for text, key, fn in (
                ("Filter Studies", "Ctrl+K", self.lab.find.setFocus),
                ("Replay", "Ctrl+R", self.lab.replay),
                ("Change Theme", "Ctrl+T", self.lab.theme),
            ):
                r = row(self.main)
                r.addWidget(QLabel(text), 1)
                r.addWidget(action(key, fn) if self.proposed else QLabel(key))
        else:
            profiles = QComboBox()
            profiles.addItems(
                ["Default", "Developer", "Photographer", "Media", "Reader", "Minimal"]
            )
            self.main.addWidget(profiles)
            if self.proposed:
                description = QLabel()
                self.side._add(description)

                def choose(i):
                    description.setText(
                        [
                            "Balanced controls",
                            "Tree and minimap",
                            "Large thumbnails",
                            "Artwork and subtitles",
                            "Sepia reading",
                            "Compact controls",
                        ][i]
                    )
                    self.replay()

                profiles.currentIndexChanged.connect(choose)
                choose(0)
        if self.study != "Appearance" or not self.proposed:
            self.main.addStretch()
