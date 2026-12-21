"""Painted sample charts and one-shot effects for the component library."""

import math
from bisect import bisect_right

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QComboBox, QLabel, QSlider, QWidget

from qv.desktop import theme

if __package__:
    from .playground_surfaces import ART, FILES, animate, row
else:
    from playground_surfaces import ART, FILES, animate, row


class Plot(QSlider):
    """Keep native slider focus, accessible values and arrow keys for point selection."""

    def __init__(self, lab, title, files):
        super().__init__(Qt.Horizontal)
        self.lab = lab
        self.files = files
        self.setAccessibleName(title)
        self.setRange(0, len(files) - 1)
        self.setMinimumHeight(166)
        self.setMouseTracking(True)
        self.points = []
        self.edges = []
        self.valueChanged.connect(self.update)

    def mouseMoveEvent(self, event):
        title = self.accessibleName()
        point = event.position()
        if title == "Pie Chart":
            offset = point - QPointF(self.width() / 2, self.height() / 2)
            if (
                offset.manhattanLength()
                and math.hypot(offset.x(), offset.y())
                < min(self.width(), self.height()) / 2 - 8
            ):
                phase = math.atan2(offset.x(), -offset.y()) % math.tau / math.tau
                self.setValue(bisect_right(self.edges, phase))
        elif title == "Treemap":
            for i, cell in enumerate(self.edges):
                if cell.contains(point):
                    self.setValue(i)
                    break
        elif title == "Radial Bar":
            offset = point - QPointF(self.width() / 2, self.height() / 2)
            step = (min(self.width(), self.height()) - 16) / (2 * (len(self.files) + 2))
            self.setValue(
                len(self.files) + 1 - round(math.hypot(offset.x(), offset.y()) / step)
            )
        elif title == "Category Bar":
            self.setValue(bisect_right(self.edges, point.x()))
        elif title in (
            "Composed Chart",
            "Spark Area",
            "Stage Bars",
            "Tracker",
            "Waterfall",
            "Bullet Chart",
        ):
            self.setValue(int((point.x() - 8) * len(self.files) / (self.width() - 16)))
        elif self.points:
            self.setValue(
                min(
                    range(len(self.points)),
                    key=lambda i: (self.points[i] - point).manhattanLength(),
                )
            )

    def mousePressEvent(self, event):
        self.setFocus()
        self.mouseMoveEvent(event)

    def paintEvent(self, event):
        lab = self.lab
        title = self.accessibleName()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(8, 8)
        w, h = self.width() - 16, self.height() - 16
        scale = len(FILES) if title == "Funnel" else 1200
        values = [size / scale for _, _, size in self.files]
        n = len(values)
        dx, dy = w / n, h / n
        accent = QColor(theme.readable(lab.accent, lab.colours))
        other = QColor("#62b5bf" if lab.settings["Theme"] == "Dark" else "#257986")
        muted = QColor(lab.line)
        tint = QColor(accent)
        tint.setAlpha(52)
        points = []

        def block(x, y, width, height, color):
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(x, y, width, height), 4, 4)

        if title in ("Pie Chart", "Progress Circle"):
            radius = min(h, w) / 2 - 3
            area = QRectF(w / 2 - radius, h / 2 - radius, radius * 2, radius * 2)
            if title == "Progress Circle":
                fraction = values[self.value()] / sum(values)
                p.setPen(QPen(muted, 6))
                p.drawEllipse(area)
                p.setPen(QPen(accent, 6))
                p.drawArc(area, 90 * 16, -round(fraction * 360 * 16))
                p.setPen(QColor(lab.fg))
                p.drawText(area, Qt.AlignCenter, f"{fraction:.1%}")
            else:
                self.edges.clear()
                start = 0
                p.setPen(QPen(QColor(lab.panel), 2))
                for i, v in enumerate(values):
                    colour = QColor(other)
                    colour.setHsv((colour.hsvHue() + 21 * i) % 360, 150, 195)
                    p.setBrush(accent if self.value() == i else colour)
                    end = start + v / sum(values)
                    p.drawPie(
                        area,
                        round((90 - 360 * start) * 16),
                        -round((end - start) * 360 * 16),
                    )
                    self.edges.append(end)
                    start = end
        elif title == "Treemap":
            self.edges.clear()
            left = 0
            for i in range(0, n, 2):
                width = w * sum(values[i : i + 2]) / sum(values)
                top = 0
                for j in range(i, i + 2):
                    height = h * values[j] / sum(values[i : i + 2])
                    rect = QRectF(left, top, width, height)
                    self.edges.append(rect.translated(8, 8))
                    col = QColor(other)
                    col.setAlpha(110 + 15 * j)
                    block(
                        left,
                        top,
                        width - 3,
                        height - 3,
                        accent if self.value() == j else col,
                    )
                    if width > 56 and height > 20:
                        p.setPen(QColor(lab.ink if self.value() == j else lab.fg))
                        p.drawText(rect, Qt.AlignCenter, str(self.files[j][2]))
                    top += height
                left += width
        elif title == "Waterfall":
            y = h
            for i, v in enumerate(values):
                height = h * v / sum(values)
                block(
                    i * dx + 1,
                    y - height,
                    dx - 2,
                    height,
                    accent if self.value() == i else other,
                )
                y -= height
                p.setPen(QPen(QColor(lab.muted), 1, Qt.DashLine))
                p.drawLine(QPointF((i + 0.8) * dx, y), QPointF((i + 1.2) * dx, y))
        elif title == "Bullet Chart":
            for i, v in enumerate(values):
                block(i * dx + 4, 0, dx - 8, h, muted)
                block(
                    i * dx + 4,
                    h * (1 - v),
                    dx - 8,
                    h * v,
                    accent if self.value() == i else other,
                )
            y = h * (1 - sum(values) / n)
            p.setPen(QPen(QColor(lab.fg), 2, Qt.DashLine))
            p.drawLine(QPointF(0, y), QPointF(w, y))
        elif title == "Radar Chart":
            center = QPointF(w / 2, h / 2)

            def polar(i, v):
                angle = i * math.tau / n
                return (
                    center
                    + QPointF(math.sin(angle), -math.cos(angle)) * v * min(h, w) / 2
                )

            p.setPen(QPen(muted, 1))
            for ring in (0.25, 0.5, 0.75, 1):
                p.drawPolygon(QPolygonF([polar(i, ring) for i in range(n)]))
            points = [polar(i, v) for i, v in enumerate(values)]
            p.setPen(QPen(accent, 2))
            p.setBrush(tint)
            p.drawPolygon(QPolygonF(points))
        elif title == "Radial Bar":
            radius = min(w, h) / 2
            step = radius / (n + 2)
            for i, v in enumerate(values):
                r = radius - (i + 1) * step
                rect = QRectF(w / 2 - r, h / 2 - r, 2 * r, 2 * r)
                p.setPen(QPen(muted, step * 0.66))
                p.drawArc(rect, 90 * 16, -360 * 16)
                p.setPen(QPen(accent if i == self.value() else other, step * 0.66))
                p.drawArc(rect, 90 * 16, round(-360 * 16 * v))

        elif title in ("Bar List", "Funnel"):
            for i, (name, _, size) in enumerate(self.files):
                y = (i + 0.5) * dy
                length = values[i]
                if title == "Funnel":
                    width = w * length
                    x = (w - width) / 2
                else:
                    x = p.fontMetrics().horizontalAdvance("Obsidian.flac") + 18
                    width = (w - x) * length
                    p.setPen(QColor(lab.fg))
                    p.drawText(QRectF(0, i * dy, x, dy), Qt.AlignVCenter, name)
                    block(x, y - 4, w - x, 8, muted)
                block(
                    x,
                    y - dy * 0.31,
                    width,
                    dy * 0.62,
                    accent if i == self.value() else other,
                )
                points.append(QPointF(w / 2, y))
        elif title == "Stage Bars":
            for i, v in enumerate(values):
                for stage in range(10):
                    color = accent if i == self.value() else other
                    block(
                        i * dx + 3,
                        h * (9 - stage) / 10,
                        dx - 6,
                        h / 10 - 3,
                        color if stage < round(v * 10) else muted,
                    )
                points.append(QPointF((i + 0.5) * dx, h / 2))
        elif title == "Category Bar":
            self.edges.clear()
            x = 0
            for i, v in enumerate(values):
                width = w * v / sum(values)
                block(
                    x, h / 2 - 18, width - 2, 36, accent if i == self.value() else other
                )
                x += width
                self.edges.append(x + 8)
        elif title in ("Heatmap", "Tracker"):
            for i, v in enumerate(values):
                if title == "Heatmap":
                    x, y, bw, bh = i % 4 * w / 4, i // 4 * h / 2, w / 4, h / 2
                else:
                    x, y, bw, bh = i * dx, h * 0.22, dx, h * 0.56
                color = QColor(other)
                color.setAlphaF(0.22 + 0.78 * v)
                block(x, y, bw - 4, bh - 4, accent if i == self.value() else color)
                points.append(QPointF(x + bw / 2, y + bh / 2))
        else:
            for fraction in (0, 0.25, 0.5, 0.75, 1):
                p.setPen(QPen(muted, 1))
                p.drawLine(QPointF(0, h * fraction), QPointF(w, h * fraction))
            for i, v in enumerate(values):
                x, y = (i + 0.5) * dx, h * (1 - v)
                if title == "Composed Chart":
                    block(x - dx * 0.32, y, dx * 0.64, h - y, other)
                    y = h * (1 - sum(values[: i + 1]) / (i + 1))
                points.append(QPointF(x, y))
            if title == "Spark Area":
                p.setPen(Qt.NoPen)
                p.setBrush(tint)
                p.drawPolygon(
                    QPolygonF([QPointF(dx / 2, h), *points, QPointF(w - dx / 2, h)])
                )
            if title != "Scatter Plot":
                p.setPen(QPen(accent, 2))
                p.drawPolyline(QPolygonF(points))
        if title in ("Radar Chart", "Scatter Plot", "Composed Chart", "Spark Area"):
            p.setPen(Qt.NoPen)
            for i, point in enumerate(points):
                p.setBrush(accent if i == self.value() else QColor(lab.fg))
                radius = 6 if i == self.value() else 3
                p.drawEllipse(point, radius, radius)
        self.points = [pt + QPointF(8, 8) for pt in points]
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(accent, 1, Qt.DashLine))
            p.drawRoundedRect(QRectF(-7, -7, w + 14, h + 14), 6, 6)
        p.end()


def charts(lab, titles, layouts, body):
    header = row(body)
    picker = QComboBox(objectName="chartFile", accessibleName="Compare File")
    picker.addItems([file[0] for file in FILES])
    header.addWidget(picker)
    details = QLabel(wordWrap=True)
    header.addWidget(details, 1)
    total = sum(size for _, _, size in FILES)

    def describe(i):
        _, kind, size = FILES[i]
        details.setText(f"{kind}   ·   {size:,} MB   ·   {size / total:.1%} of Folder")

    picker.currentIndexChanged.connect(describe)
    describe(0)

    for title, layout in zip(titles, layouts):
        files = FILES
        if title in ("Funnel", "Bar List"):
            files = sorted(FILES, key=lambda f: f[2], reverse=True)
        if title == "Funnel":
            files = [
                (
                    f"≥ {threshold} MB",
                    "",
                    sum(size >= threshold for _, _, size in FILES),
                )
                for threshold in (0, 200, 300, 500, 800, 1000)
            ]
        if title == "Delta Badge":
            badge = QLabel(objectName="metric", alignment=Qt.AlignCenter)
            layout.addWidget(badge)
            layout.addWidget(
                QLabel("Compared with average file size", alignment=Qt.AlignCenter)
            )

            def delta(i, badge=badge):
                change = FILES[i][2] / (total / len(FILES)) - 1
                badge.setText(f"{change:+.1%}")
                badge.setStyleSheet(
                    "color:"
                    + theme.readable(
                        "#4cbb9c" if change < 0 else "#e68c63", lab.colours
                    )
                )

            picker.currentIndexChanged.connect(delta)
            delta(0)
            continue
        if title == "File Statistics":
            label = QLabel(objectName="metric")
            layout.addWidget(label)
            select = QSlider(
                Qt.Horizontal, accessibleName=title, maximum=len(FILES) - 1
            )
            layout.addWidget(select)

            def update(i, label=label):
                label.setText(f"{FILES[i][2]:,} MB   ·   {FILES[i][2] / total:.1%}")

            select.valueChanged.connect(update)
            update(0)
        else:
            select = Plot(lab, title, files)
            layout.addWidget(select)
        # The funnel counts files above a threshold. All other plots track one file.
        if title != "Funnel":
            picker.currentIndexChanged.connect(
                lambda i, plot=select, data=files: plot.setValue(data.index(FILES[i]))
            )
        value = QLabel() if title in ("Funnel", "Composed Chart") else None
        if value is not None:
            layout.addWidget(value)

        def read(i, value=value, files=files, title=title, select=select):
            name, _, size = files[i]
            if title == "Funnel":
                text = f"{name}   ·   {size:,} files"
                value.setText(text)
            else:
                picker.setCurrentIndex(FILES.index(files[i]))
                text = f"{name}   ·   {size:,} MB"
                if title == "Composed Chart":
                    mean = f"Running Mean   ·   {sum(f[2] for f in files[: i + 1]) / (i + 1):.0f} MB"
                    text += "   ·   " + mean
                    value.setText(mean)
            select.setAccessibleDescription(text)

        select.valueChanged.connect(read)
        read(0)


class Effect(QWidget):
    def __init__(self, lab, title):
        super().__init__()
        self.lab = lab
        self.setAccessibleName(title)
        self.setMinimumHeight(112)
        self.t = 1
        if title in ("Pixel Reveal", "Spotlight"):
            self.art = QPixmap(str(ART))
        self.cursor = None
        self.setMouseTracking(title == "Spotlight")

    def mouseMoveEvent(self, event):
        self.cursor = event.position()
        self.update()

    def leaveEvent(self, event):
        self.cursor = None
        self.update()

    def frame(self, t):
        self.t = t
        self.update()

    def paintEvent(self, event):
        lab, t = self.lab, self.t
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        accent = QColor(theme.readable(lab.accent, lab.colours))
        title = self.accessibleName()
        if title == "Ripple":
            p.setBrush(Qt.NoBrush)
            for i in range(4):
                phase = (t + i / 4) % 1
                accent.setAlpha(round(240 * (1 - phase)))
                p.setPen(QPen(accent, 2))
                p.drawEllipse(QPointF(w / 2, h / 2), h * phase / 2, h * phase / 2)
            theme.icon("search", lab.fg).paint(
                p, int(w / 2 - 10), int(h / 2 - 10), 20, 20
            )
        elif title == "Marquee":
            text = "    ·    ".join(name for name, *_ in FILES)
            length = p.fontMetrics().horizontalAdvance(text) + 35
            p.setPen(QColor(lab.fg))
            for i in range(2):
                p.drawText(round((i - t) * length), h // 2, text)
        elif title == "Blur Text":
            words = QPixmap(w, h)
            words.fill(Qt.transparent)
            with QPainter(words) as text:
                text.setPen(QColor(lab.fg))
                font = text.font()
                font.setPixelSize(23)
                text.setFont(font)
                text.drawText(words.rect(), Qt.AlignCenter, "Fieldwork / Audio")
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawPixmap(
                self.rect(), words.scaledToWidth(max(10, round(w / (1 + 9 * (1 - t)))))
            )
        elif title in ("Pixel Reveal", "Spotlight"):
            pix = self.art.scaled(
                w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            rect = QRectF(
                (w - pix.width()) / 2, (h - pix.height()) / 2, pix.width(), pix.height()
            )
            if title == "Pixel Reveal":
                pix = pix.scaledToWidth(
                    max(8, round(pix.width() / (1 + 50 * (1 - t) ** 2)))
                )
            p.drawPixmap(rect, pix, QRectF(pix.rect()))
            if title == "Spotlight":
                light = QRadialGradient(
                    self.cursor or QPointF(w * (0.15 + 0.5 * t), h / 2), h * 0.8
                )
                light.setColorAt(0, Qt.transparent)
                light.setColorAt(1, QColor(0, 0, 0, 210))
                p.fillRect(self.rect(), light)
        elif title == "Waves":
            for j in range(9):
                path = QPainterPath()
                path.moveTo(0, h / 2)
                for x in range(1, w, 3):
                    u = x / w
                    y = h * (
                        0.5
                        + 0.42
                        * math.sin(math.pi * u)
                        * math.sin(u * 9 + j * 0.38 + t * math.tau)
                    )
                    path.lineTo(x, y)
                accent.setAlpha(75 + j * 20)
                p.setPen(QPen(accent, 2))
                p.drawPath(path)
        elif title == "Animated Beam":
            for i, icon in enumerate(("image", "music", "file-text")):
                y = (i + 0.5) * h / 3
                path = QPainterPath(QPointF(36, y))
                path.cubicTo(w * 0.48, y, w * 0.5, h / 2, w - 42, h / 2)
                p.setPen(QPen(QColor(lab.line), 2))
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
                p.setPen(Qt.NoPen)
                p.setBrush(accent)
                p.drawEllipse(path.pointAtPercent(t), 5, 5)
                theme.icon(icon, lab.fg).paint(p, 4, int(y) - 11, 22, 22)
            theme.icon("folder", accent.name()).paint(
                p, w - 34, int(h / 2) - 15, 30, 30
            )
        else:
            gradient = QLinearGradient(0, 0, w, 0)
            gradient.setColorAt(0, QColor(lab.line))
            gradient.setColorAt(max(0.01, min(0.99, t)), accent)
            gradient.setColorAt(1, QColor(lab.line))
            p.setPen(QPen(gradient, 3))
            p.drawRoundedRect(QRectF(3, h * 0.2, w - 6, h * 0.6), 14, 14)
            p.setPen(QColor(lab.fg))
            p.drawText(self.rect(), Qt.AlignCenter, "Ready to Preview")
        p.end()


def effects(lab, titles, layouts):
    for title, layout in zip(titles, layouts):
        if title in (
            "Animated Beam",
            "Shine Border",
            "Waves",
            "Blur Text",
            "Marquee",
            "Ripple",
            "Pixel Reveal",
            "Spotlight",
        ):
            effect = Effect(lab, title)
            layout.addWidget(effect)
            frame = effect.frame
        else:
            label = QLabel(objectName="metric", alignment=Qt.AlignCenter)
            layout.addWidget(label)

            def frame(t, label=label, title=title):
                if title == "Number Ticker":
                    text = f"{round(t * 4096):,} MB"
                elif title == "Typing Animation":
                    text = "Indexing Audio…"[: round(t * 15)]
                elif title == "Split Text":
                    text = (" " * round((1 - t) * 3)).join("Fieldwork")
                elif title == "Decrypted Text":
                    text = "".join(
                        c
                        if t >= (i + 1) / 11
                        else chr(65 + (i * 17 + int(t * 35)) % 26)
                        for i, c in enumerate("Survey.json")
                    )
                else:
                    text = "\n".join(f[0] for f in FILES[: 1 + round(t * 2)])
                label.setText(text)

        if lab.settings["Motion"] in ("Off", "Reduced"):
            frame(1)
        else:
            frame(0)
            animation = animate(
                layout.parentWidget(),
                lab.settings["Duration"]
                * (6 if lab.settings["Motion"] == "Expressive" else 4),
                frame,
            )
            animation.start()
