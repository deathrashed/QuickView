"""Edit a bounded preview, replay the same normalised gestures on the worker's original."""

from string import Template

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)


def _background(rgb, tolerance):
    from PIL import Image, ImageChops, ImageDraw, ImageOps

    diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, rgb.getpixel((0, 0))))
    r, g, b = diff.split()
    distance = ImageChops.lighter(r, ImageChops.lighter(g, b))
    mask = distance.point(lambda x: 255 if x <= tolerance * 2.55 else 0)
    # Flood a small connectivity map, then intersect with the full-size colour mask.
    sample = mask.copy()
    sample.thumbnail((384, 384), Image.Resampling.NEAREST)
    border = ImageOps.expand(sample, 1, 255)
    ImageDraw.floodfill(border, (0, 0), 128)
    connected = border.crop((1, 1, sample.width + 1, sample.height + 1)).point(
        lambda x: 255 if x == 128 else 0
    )
    return ImageOps.invert(
        ImageChops.darker(mask, connected.resize(mask.size, Image.Resampling.BILINEAR))
    )


def _adjust(image, edits):
    from PIL import Image, ImageChops, ImageEnhance

    rgba = image.convertToFormat(QImage.Format_RGBA8888)
    src = Image.frombuffer(
        "RGBA", (rgba.width(), rgba.height()), rgba.constBits(), "raw", "RGBA", 0, 1
    )
    rgb = src.convert("RGB")
    alpha = src.getchannel("A")
    if edits.get("remove"):
        alpha = ImageChops.darker(alpha, _background(rgb, edits.get("tolerance", 10)))
    for key, enhance in (
        ("brightness", ImageEnhance.Brightness),
        ("contrast", ImageEnhance.Contrast),
        ("saturation", ImageEnhance.Color),
    ):
        if edits.get(key):
            rgb = enhance(rgb).enhance(1 + edits[key] / 100)
    if edits.get("vibrance"):
        saturation = rgb.convert("HSV").getchannel("S")
        vivid = ImageEnhance.Color(rgb).enhance(1 + edits["vibrance"] / 100)
        rgb = Image.composite(rgb, vivid, saturation)
    rgb.putalpha(alpha)
    return QImage(rgb.tobytes(), rgb.width, rgb.height, QImage.Format_RGBA8888).copy()


def _point(rect, xy):
    return QPointF(
        rect.left() + xy[0] * rect.width(), rect.top() + xy[1] * rect.height()
    )


def _marks(painter, rect, marks):
    painter.setRenderHint(QPainter.Antialiasing)
    for tool, colour, points in marks:
        pen = QPen(
            QColor(colour),
            max(1, min(rect.width(), rect.height()) * 0.009),
            Qt.SolidLine,
            Qt.RoundCap,
            Qt.RoundJoin,
        )
        painter.setPen(pen)
        a, b = _point(rect, points[0]), _point(rect, points[-1])
        if tool == "Pen":
            path = QPainterPath(a)
            for point in points[1:]:
                path.lineTo(_point(rect, point))
            painter.drawPath(path)
        elif tool == "Box":
            painter.drawRect(QRectF(a, b).normalized())
        else:
            painter.drawLine(a, b)
            length = max(1, (b - a).manhattanLength())
            delta = (b - a) * min(0.45, pen.widthF() * 6 / length)
            perp = QPointF(-delta.y(), delta.x()) * 0.55
            painter.drawLine(b, b - delta + perp)
            painter.drawLine(b, b - delta - perp)


def render(image, edits):
    result = _adjust(image, edits)
    rect = QRectF(result.rect())
    if edits.get("marks"):
        with QPainter(result) as painter:
            _marks(painter, rect, edits["marks"])
    if crop := edits.get("crop"):
        box = (
            QRectF(_point(rect, crop[:2]), _point(rect, crop[2:]))
            .normalized()
            .toRect()
            .intersected(result.rect())
        )
        if box.isEmpty():
            raise ValueError("Select a larger crop.")
        result = result.copy(box)
    return result


class Canvas(QWidget):
    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.split = None
        self.setMinimumSize(280, 210)
        self.setAccessibleName("Image Editing Canvas")
        self.setCursor(Qt.CrossCursor)
        self.points = []
        self.rect_image = QRectF()

    def compare(self, enabled):
        self.points = []
        self.setCursor(Qt.SplitHCursor if enabled else Qt.CrossCursor)
        self.setFocusPolicy(Qt.StrongFocus if enabled else Qt.NoFocus)
        if enabled:
            self.setFocus(Qt.OtherFocusReason)
            self.move_split(0.5)
        else:
            self.split = None
            self.setAccessibleDescription("")
            self.update()

    def move_split(self, fraction):
        self.split = min(1, max(0, fraction))
        self.setAccessibleDescription(f"Before {self.split:.0%}, after {1 - self.split:.0%}")
        self.update()

    def event(self, event):
        if self.split is not None and event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress):
            keys = {Qt.Key_Left: self.split - 0.05, Qt.Key_Right: self.split + 0.05,
                    Qt.Key_Home: 0, Qt.Key_End: 1}
            if event.key() in keys:
                event.accept()
                if event.type() == QEvent.KeyPress:
                    self.move_split(keys[event.key()])
                return True
        return super().event(event)

    def paintEvent(self, event):
        colours = self.dialog.preview_window.theme
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(colours["bg"]))
        img = self.dialog.preview
        size = img.size().scaled(self.size(), Qt.KeepAspectRatio)
        rect = self.rect_image = QRectF(0, 0, size.width(), size.height())
        rect.moveCenter(QRectF(self.rect()).center())
        p.setClipRect(rect)
        if self.dialog.remove.isChecked() or img.hasAlphaChannel():
            checker = QColor(colours["surface_head"])
            for y in range(0, self.height(), 14):
                for x in range(y // 14 % 2 * 14, self.width(), 28):
                    p.fillRect(x, y, 14, 14, checker)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if self.split is not None:
            x = rect.left() + round(self.split * rect.width())
            p.setClipRect(rect.adjusted(0, 0, x - rect.right(), 0))
            p.drawImage(rect, self.dialog.base)
            p.setClipRect(rect.adjusted(x - rect.left(), 0, 0, 0))
        p.drawImage(rect, img)
        _marks(p, rect, self.dialog.edits["marks"])
        crop = self.dialog.edits.get("crop")
        if self.points:
            if self.dialog.tool.currentText() == "Crop":
                crop = self.points[0] + self.points[-1]
            else:
                _marks(p, rect, [self.stroke()])
        if crop:
            selected = QRectF(
                _point(rect, crop[:2]), _point(rect, crop[2:])
            ).normalized()
            shade = QPainterPath()
            shade.addRect(rect)
            shade.addRect(selected)
            p.fillPath(shade, QColor(0, 0, 0, 158))
            p.setPen(QPen(QColor(colours["ring"]), 2))
            p.drawRect(selected)
        if self.split is not None:
            p.setClipping(False)
            p.fillRect(QRectF(x - 1, rect.top(), 2, rect.height()), Qt.white)
            handle = QRectF(x - 14, rect.center().y() - 14, 28, 28)
            p.setPen(Qt.black)
            p.setBrush(Qt.white)
            p.drawEllipse(handle)
            p.drawText(handle, Qt.AlignCenter, "↔")
        p.end()

    def stroke(self):
        return (self.dialog.tool.currentText(), self.dialog.colour, self.points)

    def relative(self, event):
        pos = event.position() - self.rect_image.topLeft()
        return [
            round(min(1, max(0, v)), 5)
            for v in (
                pos.x() / self.rect_image.width(),
                pos.y() / self.rect_image.height(),
            )
        ]

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect_image.contains(
            event.position()
        ):
            if self.split is not None:
                self.move_split(self.relative(event)[0])
            else:
                self.points = [self.relative(event)]

    def mouseMoveEvent(self, event):
        if self.split is not None and event.buttons() & Qt.LeftButton:
            self.move_split(self.relative(event)[0])
        if self.points:
            if self.dialog.tool.currentText() != "Pen" or len(self.points) >= 1200:
                self.points = (
                    self.points[:1]
                    if self.dialog.tool.currentText() != "Pen"
                    else self.points[:-1]
                )
            self.points.append(self.relative(event))
            self.update()

    def mouseReleaseEvent(self, event):
        if self.split is not None and event.button() == Qt.LeftButton:
            self.move_split(self.relative(event)[0])
        if not self.points:
            return
        self.points.append(self.relative(event))
        d = self.dialog
        if d.tool.currentText() == "Crop":
            if all(abs(a - b) > 0.005 for a, b in zip(self.points[0], self.points[-1])):
                d.history.append(d.edits.get("crop"))
                d.edits["crop"] = self.points[0] + self.points[-1]
        elif sum(len(mark[2]) for mark in d.edits["marks"]) + len(self.points) <= 3500:
            d.history.append("mark")
            d.edits["marks"].append(self.stroke())
        else:
            d.hint.setText("Annotation limit reached. Undo a stroke or save a copy.")
        self.points = []
        d.undo.setEnabled(bool(d.history))
        self.update()


class Editor(QScrollArea):
    def __init__(self, window, image):
        from qv.desktop import settings_ui, theme
        from qv.preview import action_ui, views

        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setAccessibleName("Image Adjustments")
        self.preview_window = window
        self._checkbox_colours = None
        c = window.theme
        views.set_theme_style(self, Template(settings_ui.BUTTON_STYLE + """
            QLabel, QCheckBox { color: $text; }
            QCheckBox { border: 1px solid transparent; border-radius: $radius_btn; padding: 2px; }
            QCheckBox:focus { border-color: $ring; }
        """), c)
        self.edits = {"marks": []}
        self.history = []
        self.colour = "#ff633e"
        self.preview = self.base = (
            image.scaled(960, 960, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            if max(image.width(), image.height()) > 960
            else image
        )
        self.canvas = Canvas(self)
        panel = QWidget()
        panel.setObjectName("inspBody")
        self.setWidget(panel)
        self.refresh_indicators()
        side = QVBoxLayout(panel)
        side.setContentsMargins(16, 14, 16, 16)
        side.setSpacing(10)
        side.addWidget(QLabel("Crop & Annotate", objectName="inspTitle"))
        controls = QHBoxLayout()
        side.addLayout(controls)
        self.tool = QComboBox()
        self.tool.setAccessibleName("Drawing Tool")
        self.tool.addItems(["Crop", "Pen", "Arrow", "Box"])
        controls.addWidget(self.tool, 1)
        colour = action_ui.FramedButton("Colour", radius=6)
        colour.setProperty("variant", "outline")
        colour.setIcon(theme.icon("palette", c["text"]))
        controls.addWidget(colour)

        def style_swatch():
            views.set_theme_style(colour, Template(f"""
                QPushButton {{ border-bottom: 3px solid {self.colour}; }}
            """), window.theme)

        def pick():
            value = QColorDialog.getColor(QColor(self.colour), self)
            if value.isValid():
                self.colour = value.name()
                style_swatch()

        colour.clicked.connect(pick)
        style_swatch()
        self.undo = action_ui.FramedButton("Undo Mark or Crop", radius=6)
        self.undo.setProperty("variant", "secondary")
        self.undo.setIcon(theme.icon("rotate-ccw", c["text"]))
        self.undo.setDisabled(True)
        self.undo.clicked.connect(self.revert)
        side.addWidget(self.undo)
        self.compare = QCheckBox("Before && After")
        self.compare.setAccessibleName("Before & After")
        self.compare.toggled.connect(self.canvas.compare)
        self.compare.toggled.connect(self.tool.setDisabled)
        self.compare.toggled.connect(colour.setDisabled)
        side.addWidget(self.compare)
        side.addSpacing(10)
        side.addWidget(QLabel("Adjust Colours", objectName="inspTitle"))
        adjustments = QGridLayout()
        adjustments.setColumnStretch(1, 1)
        adjustments.setVerticalSpacing(12)
        side.addLayout(adjustments)
        self.timer = QTimer(self, interval=55, singleShot=True)
        self.timer.timeout.connect(self.refresh)
        self.remove = QCheckBox("Remove Background")
        self.remove.setToolTip("Remove the top-left colour from connected edges.")
        self.remove.toggled.connect(self.schedule)
        self.sliders = {}
        for i, label in enumerate(("Brightness", "Contrast", "Saturation", "Vibrance", "Tolerance")):
            tolerance = label == "Tolerance"
            if tolerance:
                adjustments.addWidget(self.remove, i, 0, 1, 3)
                i += 1
            slider = QSlider(Qt.Horizontal)
            slider.setAccessibleName(label)
            slider.setRange(0 if tolerance else -100, 100)
            slider.setValue(10 if tolerance else 0)
            if tolerance:
                slider.setEnabled(False)
                self.remove.toggled.connect(slider.setEnabled)
            self.sliders[label.lower()] = slider
            value = QLabel(str(slider.value()))
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            value.setMinimumWidth(value.fontMetrics().horizontalAdvance("-100"))
            slider.valueChanged.connect(value.setNum)
            slider.valueChanged.connect(self.schedule)
            adjustments.addWidget(QLabel(label), i, 0)
            adjustments.addWidget(slider, i, 1)
            adjustments.addWidget(value, i, 2)
        self.hint = QLabel(objectName="inspCard")
        self.hint.setWordWrap(True)
        side.addWidget(self.hint)
        tolerance_slider = self.sliders["tolerance"]

        def update_hint():
            if self.compare.isChecked():
                text = "Drag or use the arrow keys to compare the original on the left with your edits on the right."
            elif self.remove.isChecked():
                text = f"Remove edge-connected pixels within {tolerance_slider.value()}% of the top-left colour."
            else:
                text = "Drag on the image to crop or annotate. The original stays unchanged."
            self.hint.setText(text)

        self.compare.toggled.connect(update_hint)
        self.remove.toggled.connect(update_hint)
        tolerance_slider.valueChanged.connect(update_hint)
        update_hint()
        buttons = self.buttons = QDialogButtonBox(
            QDialogButtonBox.Cancel | QDialogButtonBox.Reset
        )
        save = buttons.addButton("Save Copy", QDialogButtonBox.AcceptRole)
        save.setProperty("variant", "default")
        save.setIcon(theme.icon("arrow-down-to-line", c["on_active"]))
        buttons.button(QDialogButtonBox.Cancel).setProperty("variant", "outline")
        buttons.button(QDialogButtonBox.Reset).setProperty("variant", "destructive")
        buttons.button(QDialogButtonBox.Reset).clicked.connect(self.reset)
        side.addWidget(buttons)
        side.addStretch()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.StyleChange and self.widget() is not None:
            self.refresh_indicators()

    def refresh_indicators(self):
        from qv.desktop.theme import checkbox_style

        colours = self.preview_window.theme
        if colours != self._checkbox_colours:
            self._checkbox_colours = colours.copy()
            # The checkmark SVG depends on the contrast against the current accent.
            self.widget().setStyleSheet(checkbox_style(colours))

    def schedule(self):
        self.edits.update(
            {key: s.value() for key, s in self.sliders.items()},
            remove=self.remove.isChecked(),
        )
        self.timer.start()

    def refresh(self):
        self.preview = _adjust(self.base, self.edits)
        self.canvas.update()

    def revert(self):
        item = self.history.pop()
        if item == "mark":
            self.edits["marks"].pop()
        elif item is None:
            self.edits.pop("crop", None)
        else:
            self.edits["crop"] = item
        self.undo.setEnabled(bool(self.history))
        self.canvas.update()

    def reset(self):
        self.compare.setChecked(False)
        self.history.clear()
        self.edits = {"marks": []}
        self.undo.setDisabled(True)
        self.remove.setChecked(False)
        for key, slider in self.sliders.items():
            slider.setValue(10 if key == "tolerance" else 0)
        self.schedule()
