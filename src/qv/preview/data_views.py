"""Interactive views for bounded tables and structured text."""

import html
import math
from statistics import quantiles

from PySide6.QtCore import QEvent, QPointF, QRectF, QSignalBlocker, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QComboBox,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QSlider,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStyledItemDelegate,
    QTableView,
    QTableWidgetItem,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from qv.desktop import theme as palette
from qv.desktop.theme import readable
from qv.preview import action_ui, views, gauges


def split_source(shell, doc, settings):
    source = doc.get("split_source")
    if not isinstance(source, str) or not source:
        return
    button = shell.bar.add_button("Split", "Show Source Beside Preview")
    button.setObjectName("splitSource")
    button.setFixedWidth(button.fontMetrics().horizontalAdvance(button.text()) + 22)
    button.setCheckable(True)
    pane = None

    def toggle(show):
        nonlocal pane
        if pane is None:
            split = QSplitter(Qt.Horizontal)
            split.setChildrenCollapsible(False)
            body = shell.body()
            if isinstance(body, QSplitter) and body.orientation() == Qt.Vertical:
                split.addWidget(body.widget(0))
                body.insertWidget(0, split)
            else:
                split.addWidget(body)
                shell.set_body(split)
            pane = QPlainTextEdit()
            pane.setObjectName("dataSource")
            pane.setAccessibleName("Source")
            pane.setReadOnly(True)
            pane.setLineWrapMode(QPlainTextEdit.NoWrap)
            pane.setPlainText(
                source[:128000]
                + ("\n… [Source truncated]" if len(source) > 128000 else "")
            )
            split.addWidget(pane)
            split.setSizes([450, 300])
        pane.setVisible(show)

    button.toggled.connect(toggle)
    # A HAR source can contain cookies and bearer tokens. Always require an explicit reveal.
    if settings["data_view"] == "split" and not doc.get("sensitive_source"):
        button.setChecked(True)


def progress(name, done, total):
    bar = QProgressBar()
    bar.setObjectName("dataProgress")
    bar.setAccessibleName(name)
    bar.setRange(0, max(1, total))
    bar.setValue(done)
    bar.setFormat(f"{name}   %v/{total}")
    return bar


def sqlite_details(window, inspector, tabs, doc, graph):
    """Use the current read-only page and the worker's bounded schema summary."""
    table = tabs.widget(0)
    edges = doc.get("relationships", [])[:100]
    foreign = {field for child, field, _, _ in edges if child == doc["table"]}
    schema = doc["schema"]
    types = {}
    for name, detail in schema:
        if isinstance(detail, str):
            types.setdefault(name, detail)

    def jump(column):
        tabs.setCurrentWidget(table)
        table.showColumn(column)
        table.frozen.pin(table.frozen.count)
        table.setCurrentCell(max(0, table.currentRow()), column)
        table.scrollToItem(table.currentItem(), QAbstractItemView.PositionAtCenter)
        table.setFocus()

    inspector.section("Schema", views.plural(table.columnCount(), "column"),
                      hint="Select a field to show its column on the Data tab")
    for i, name in enumerate(doc["headers"]):
        kind = types.get(name, "")
        role = "Indexed" if i in doc.get("indexed", ()) else ""
        if kind.endswith(" · Primary Key"):
            kind = kind.removesuffix(" · Primary Key")
            role = "Primary Key"
        elif name in foreign:
            role = "Foreign Key"
        label = f"{name} · {kind}" if kind else name
        callback = (lambda c=i: jump(c)) if table.rowCount() else None
        row, = inspector.items([(None, label, role, callback)])
        if callback:
            row.setAccessibleName(f"Go to {name}")
            row.setAccessibleDescription(f"{kind} {role}".strip())

    def copy_schema():
        text = "\n".join(f"{name}\t{detail}" for name, detail in schema)
        window._copy_text(text, "Schema copied")

    inspector.file_actions([("Copy Schema", copy_schema)])
    inspector.section("Relationships", str(len(edges)), hint="Up to 100 foreign keys in this snapshot")
    if graph is None:
        inspector.note("No foreign keys in this snapshot.")
        return
    for child, field, parent, key in edges[:4]:
        label = views.FitLabel(f"{child}.{field} → {parent}.{key or 'Primary Key'}")
        inspector._add(label).setObjectName("inspVal")
    inspector.file_actions([
        ("View Relationships", lambda: tabs.setCurrentWidget(graph)),
        ("Copy Relationships", lambda: window._copy_text(graph.accessibleDescription(), "Relationships copied")),
    ])


def relationships(edges, theme):
    scene = QGraphicsScene()
    graph = QGraphicsView(scene)
    scene.setParent(graph)
    graph.setAccessibleName("Foreign Keys")
    graph.setBackgroundBrush(QColor(theme["bg"]))
    descriptions = []
    for i, (child, field, parent, key) in enumerate(edges[:100]):
        y = i * 64
        names = [f"{child}.{field}", f"{parent}.{key or 'Primary Key'}"]
        descriptions.append(" → ".join(names))
        for x, name in zip((0, 284), names):
            scene.addRect(
                x,
                y,
                228,
                44,
                QPen(QColor(theme["line"])),
                QBrush(QColor(theme["bg_alt"])),
            )
            label = scene.addSimpleText(
                graph.fontMetrics().elidedText(name, Qt.ElideMiddle, 210)
            )
            label.setToolTip(name.replace("<", "&lt;"))
            label.setBrush(QColor(theme["text"]))
            label.setPos(x + 8, y + 12)
        pen = QPen(QColor(theme["accent"]), 2)
        scene.addLine(228, y + 22, 284, y + 22, pen)
        for dy in (-6, 6):
            scene.addLine(275, y + 22 + dy, 284, y + 22, pen)
    graph.setAccessibleDescription("\n".join(descriptions))
    return graph


def _number(text):
    try:
        n = float(text)
    except (ValueError, TypeError, OverflowError):
        return None
    return n if math.isfinite(n) else None


def add_chart(shell, table, numeric):
    table.chart = None

    def switch(mode):
        if mode == "Chart" and table.chart is None:
            table.chart = SeriesChart(table, numeric, shell.theme)
            split = QSplitter(Qt.Vertical, objectName="chartSplit")
            split.setChildrenCollapsible(False)
            split.setHandleWidth(5)
            split.addWidget(shell.body())
            split.addWidget(table.chart)
            split.setStretchFactor(0, 1)
            split.setStretchFactor(1, 1)
            split.setSizes([350, 250])
            shell.set_body(split)
        if table.chart is not None:
            table.chart.setVisible(mode == "Chart")

    shell.mode_changed.connect(switch)


def _ratio(value, low, high):
    if low == high:
        return 0.5
    if math.isinf(high - low):
        return (value / 2 - low / 2) / (high / 2 - low / 2)
    return (value - low) / (high - low)


def _cell_number(table, row, column):
    item = table.item(row, column)
    return _number(item.text().replace(",", "")) if item else None


class ColumnTrace(QSlider):
    """A scrubber in source order. Missing values leave gaps in the trace."""

    def __init__(self, table, column, theme):
        super().__init__(Qt.Horizontal, objectName="columnTrace")
        self.table, self.column, self.theme = table, column, theme
        self.ink = QColor(readable(views.CHART_COLOURS[0], theme))
        self.setFixedHeight(84)
        self.setAccessibleName("Explore " + table.horizontalHeaderItem(column).text())
        self.setCursor(Qt.CrossCursor)
        self.refresh()
        self.actionTriggered.connect(lambda: self.choose(self.sliderPosition()))
        table.currentCellChanged.connect(self.follow)

    def refresh(self):
        self.rows = [r for r in range(self.table.rowCount()) if not self.table.isRowHidden(r)]
        self.indices = {r: i for i, r in enumerate(self.rows)}
        values = [_cell_number(self.table, r, self.column) for r in self.rows]
        numbers = [v for v in values if v is not None]
        low, high = min(numbers, default=0), max(numbers, default=0)
        self.levels = [_ratio(v, low, high) if v is not None else None for v in values]
        with QSignalBlocker(self):
            self.setRange(0, max(0, len(values)-1))
        self.follow(self.table.currentRow(), self.column)
        self.setEnabled(bool(self.rows))

    def follow(self, row, column):
        if column != self.column:
            return
        self.marker = self.indices.get(row)
        if self.marker is None:
            text = "Select a Row" if self.rows else "No Rows"
        else:
            with QSignalBlocker(self):
                self.setValue(self.marker)
            value = self.table.item(row, column).text() if self.levels[self.marker] is not None else "Missing"
            text = f"Row {row + 1:,}   ·   {value}"
        self.setAccessibleDescription(text)
        self.update()

    def choose(self, index):
        if self.rows:
            self.table.setCurrentCell(self.rows[index], self.column)

    def event(self, event):
        if event.type() == QEvent.ShortcutOverride and event.key() in (
            Qt.Key_Left, Qt.Key_Right, Qt.Key_Home, Qt.Key_End
        ):
            event.accept()
            return True
        return super().event(event)

    def mousePressEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            index = round((event.position().x() - 6) * self.maximum() / max(1, self.width()-12))
            self.choose(max(0, min(index, self.maximum())))

    mouseMoveEvent = mousePressEvent

    def paintEvent(self, event):
        area = QRectF(self.rect()).adjusted(6, 6, -6, -26)
        ink = self.ink
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing, len(self.rows) <= self.width())
            p.setPen(QColor(self.theme["text"]))
            p.drawText(self.rect(), Qt.AlignBottom | Qt.AlignHCenter,
                       p.fontMetrics().elidedText(self.accessibleDescription(), Qt.ElideRight, self.width()))
            path = QPainterPath()
            for i, level in enumerate(self.levels):
                x = area.left() + area.width() * _ratio(i, 0, self.maximum())
                if i == self.marker:
                    p.setPen(QPen(ink, 1, Qt.DashLine))
                    p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
                if level is None:
                    continue
                y = area.bottom() - level * area.height()
                if not i or self.levels[i-1] is None:
                    path.moveTo(x, area.bottom())
                path.lineTo(x, y)
                if i == self.maximum() or self.levels[i+1] is None:
                    path.lineTo(x, area.bottom())
                if i == self.marker or len(self.rows) < 30:
                    p.setPen(Qt.NoPen)
                    p.setBrush(ink)
                    radius = 5 if i == self.marker else 2
                    p.drawEllipse(QPointF(x,y), radius, radius)
            fill = QColor(ink)
            fill.setAlpha(50)
            p.fillPath(path, fill)
            p.strokePath(path, QPen(ink, 1.5))
            if self.hasFocus():
                p.setBrush(Qt.NoBrush)
                p.setPen(ink)
                p.drawRect(self.rect().adjusted(0, 0, -1, -1))


class SeriesChart(QWidget):
    """Explore the visible, bounded rows without changing table order or values."""

    def __init__(self, table, numeric, theme):
        super().__init__(objectName="seriesChart")
        self.table = table
        self.theme = theme
        self.ink = QColor(readable(views.CHART_COLOURS[0], theme))
        self.setAccessibleName("Column Chart")
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(130)
        self.series = QComboBox()
        self.series.setAccessibleName("Chart Column")
        self.series.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for col, enabled in enumerate(numeric):
            if enabled:
                self.series.addItem(table.horizontalHeaderItem(col).text(), col)
        self.series.setCurrentIndex(max(0, self.series.findData(table.currentColumn())))
        self.kind = QComboBox()
        self.kind.setAccessibleName("Chart Style")
        self.kind.addItems(["Bars", "Area", "Line", "Heatmap", "Histogram", "Box Plot"])
        if self.series.count() > 1:
            self.kind.addItem("Scatter")
        self.x_axis = None
        self.caption = views.FitLabel("")
        self.caption.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout = QVBoxLayout(self)
        controls = self.controls = QHBoxLayout()
        controls.addWidget(self.series, 2)
        controls.addWidget(self.kind)
        controls.addWidget(self.caption, 3)
        layout.addLayout(controls)
        layout.addStretch()
        self.series.currentIndexChanged.connect(lambda: self.refresh(select=True))
        self.kind.currentTextChanged.connect(self.change_style)
        table.currentCellChanged.connect(self.follow)
        self.refresh()

    def change_style(self, mode):
        scatter = mode == "Scatter"
        if scatter and self.x_axis is None:
            self.x_axis = QComboBox()
            self.x_axis.setAccessibleName("X Axis")
            self.x_axis.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self.x_axis.setModel(self.series.model())
            self.x_axis.setCurrentIndex(int(self.series.currentIndex() == 0))
            self.x_axis.currentIndexChanged.connect(lambda: self.refresh())
            self.x_label, self.y_label = QLabel("X"), QLabel("Y")
            self.controls.insertWidget(0, self.y_label)
            self.controls.insertWidget(0, self.x_axis, 2)
            self.controls.insertWidget(0, self.x_label)
        if self.x_axis:
            for widget in (self.x_label, self.x_axis, self.y_label):
                widget.setVisible(scatter)
            self.series.setAccessibleName("Y Axis" if scatter else "Chart Column")
        if mode in ("Scatter", "Histogram"):
            self.layout().insertWidget(1, self.caption)
            self.caption.setAlignment(Qt.AlignCenter)
        elif self.controls.indexOf(self.caption) < 0:
            self.controls.addWidget(self.caption, 3)
            self.caption.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.refresh()

    def refresh(self, select=False):
        mode = self.kind.currentText()
        column = self.series.currentData()
        x_column = self.x_axis.currentData() if mode == "Scatter" else None
        self.rows, self.values, self.x_values = [], [], []
        for r in range(self.table.rowCount()):
            if self.table.isRowHidden(r):
                continue
            value = _cell_number(self.table, r, column)
            if x_column is not None:
                x = _cell_number(self.table, r, x_column)
                if x is None or value is None:
                    continue
                self.x_values.append(x)
            elif mode in ("Histogram", "Box Plot") and value is None:
                continue
            self.rows.append(r)
            self.values.append(value)
        self.summary = ""
        if self.rows and mode == "Box Plot":
            self.values, self.rows = zip(*sorted(zip(self.values, self.rows)))
            # Inclusive quartiles can multiply observations by four before dividing.
            if len(self.rows) == 1:
                quartiles = self.values * 3
            elif math.isinf(max(abs(self.values[0]), abs(self.values[-1])) * 4):
                quartiles = [q * 4 for q in quantiles((v / 4 for v in self.values), method="inclusive")]
            else:
                quartiles = quantiles(self.values, method="inclusive")
            self.five = (self.values[0], *quartiles, self.values[-1])
            self.summary = " · ".join(f"{label} {v:g}" for label, v in
                                      zip(("Min", "Q1", "Median", "Q3", "Max"), self.five))
        self.indices = {row: i for i, row in enumerate(self.rows)}
        if self.rows and mode == "Histogram":
            self.histogram()
        if self.x_values:
            self.x_range = min(self.x_values), max(self.x_values)
        numbers = [v for v in self.values if v is not None]
        if mode not in ("Scatter", "Heatmap") or not numbers:
            numbers.append(0)
        self.low, self.high = min(numbers), max(numbers)
        row = self.table.currentRow()
        self.inspect(self.indices.get(row, 0), select)

    def histogram(self):
        low, high = min(self.values), max(self.values)
        bins = 1 if low == high else min(14, math.ceil(math.sqrt(len(self.values))))
        counts, representatives = [0] * bins, [None] * bins
        for row, value in zip(self.rows, self.values):
            i = min(bins - 1, int(_ratio(value, low, high) * bins))
            self.indices[row] = i
            if counts[i] == 0:
                representatives[i] = row
            counts[i] += 1
        self.rows, self.values = representatives, counts
        self.edges = [low * (1 - i / bins) + high * (i / bins) for i in range(bins)] + [high]

    def follow(self, row, column):
        series = self.series.findData(column)
        if series >= 0 and series != self.series.currentIndex():
            with QSignalBlocker(self.series):
                self.series.setCurrentIndex(series)
            self.refresh()
        elif row in self.indices:
            self.inspect(self.indices[row])

    def inspect(self, index, select=False):
        self.index = max(0, min(index, len(self.rows) - 1))
        text = "No Rows"
        if self.rows:
            row = self.rows[self.index]
            col = self.series.currentData()
            if self.kind.currentText() == "Histogram":
                lo, hi = self.edges[self.index:self.index + 2]
                end = "≤" if self.index == len(self.rows) - 1 else "<"
                interval = f"{lo:g} ≤ x {end} {hi:g}" if lo != hi else f"{lo:g}"
                text = f"{interval} · {views.plural(self.values[self.index], 'row')}"
            else:
                item = self.table.item(row, col)
                value = item.text() if self.values[self.index] is not None else "Missing"
                text = f"Row {row + 1:,}  ·  {value}"
                if self.x_values:
                    x_value = self.table.item(row, self.x_axis.currentData()).text()
                    text = f"Row {row + 1:,}  ·  {self.x_axis.currentText()} {x_value}  ·  {self.series.currentText()} {value}"
            if select and row is not None:
                self.table.setCurrentCell(row, col)
        self.caption.setText(text)
        details = text if self.x_values else f"{self.series.currentText()} · {text}"
        self.setAccessibleDescription(details + (" · " + self.summary if self.summary else ""))
        self.update()

    def event(self, event):
        if event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress):
            keys = {Qt.Key_Left: -1, Qt.Key_Right: 1}
            if self.kind.currentText() == "Heatmap" and self.rows:
                columns, _, _ = self.grid(self.plot())
                keys.update({Qt.Key_Up: -columns, Qt.Key_Down: columns})
            if event.key() in keys:
                event.accept()
                if event.type() == QEvent.KeyPress:
                    self.inspect(self.index + keys[event.key()], True)
                return True
        return super().event(event)

    def plot(self):
        top = max(self.series.geometry().bottom(), self.caption.geometry().bottom())
        if self.kind.currentText() == "Heatmap":
            return QRectF(self.rect()).adjusted(12, top + 12, -12, -32)
        return QRectF(self.rect()).adjusted(62, top + 16, -16, -26)

    def grid(self, area):
        count = len(self.rows)
        aspect = max(1, area.width()) / max(1, area.height())
        columns = max(1, min(count, round(math.sqrt(count * aspect / 1.5))))
        return columns, area.width() / columns, area.height() / math.ceil(count / columns)

    def point(self, area, i):
        value = self.values[i]
        if self.kind.currentText() == "Heatmap":
            cols, dx, dy = self.grid(area)
            return area.topLeft() + QPointF((i % cols + .5) * dx, (i // cols + .5) * dy)
        if self.summary:
            x = _ratio(value, self.five[0], self.five[-1])
            return QPointF(area.left() + x * area.width(), area.center().y())
        x = (_ratio(self.x_values[i], *self.x_range) if self.x_values else (i + 0.5) / len(self.rows))
        y = _ratio(value or 0, self.low, self.high)
        return QPointF(area.left() + x * area.width(), area.bottom() - y * area.height())

    def mouseMoveEvent(self, event):
        area = self.plot()
        pos = event.position()
        if self.rows and not area.isEmpty() and area.contains(pos):
            if self.kind.currentText() == "Heatmap":
                cols, dx, dy = self.grid(area)
                col = int((pos.x() - area.left()) / dx)
                index = int((pos.y() - area.top()) / dy) * cols + col
                if col >= cols or index >= len(self.rows):
                    QToolTip.hideText()
                    return
            elif self.x_values or self.summary:
                index = min(range(len(self.rows)), key=lambda i: math.dist(self.point(area, i).toTuple(), pos.toTuple()))
            else:
                index = int((pos.x() - area.left()) * len(self.rows) / area.width())
            self.inspect(index, bool(event.buttons() & Qt.LeftButton))
            QToolTip.showText(event.globalPosition().toPoint(),
                              f"<qt>{html.escape(self.accessibleDescription())}</qt>", self)
        else:
            QToolTip.hideText()

    mousePressEvent = mouseMoveEvent

    def paintEvent(self, event):
        area = self.plot()
        if area.isEmpty():
            return
        ink = self.ink
        fill = QColor(ink)
        fill.setAlpha(55)
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QColor(self.theme["text"]))
            if not self.rows:
                p.drawText(area, Qt.AlignCenter, "No Rows")
                return
            if self.kind.currentText() == "Heatmap":
                self.draw_heatmap(p, area)
                return
            if self.summary:
                self.draw_box(p, area, ink, fill)
            else:
                self.draw_series(p, area, ink, fill)
            selected = self.point(area, self.index)
            p.setPen(QPen(QColor(self.theme["text"]), 1, Qt.DashLine))
            p.drawLine(QPointF(selected.x(), area.top()), QPointF(selected.x(), area.bottom()))
            if self.values[self.index] is not None:
                p.setPen(QPen(QColor(self.theme["bg"]), 2))
                p.setBrush(ink)
                p.drawEllipse(selected, 5, 5)
            if self.hasFocus():
                p.setBrush(Qt.NoBrush)
                p.setPen(ink)
                p.drawRect(self.rect().adjusted(1, 1, -1, -1))

    def draw_heatmap(self, p, area):
        cols, dx, dy = self.grid(area)
        gap = min(3, dx / 10, dy / 10)
        colours = [QColor(c) for c in (palette.TABASCO, palette.GRENADIER, palette.SCARLET,
                                      palette.BLAZE, palette.ORANGE, palette.AMBER, palette.GOLD, palette.TURBO)]
        font = p.font()
        for i, value in enumerate(self.values):
            tile = QRectF(area.left() + i % cols * dx, area.top() + i // cols * dy, dx, dy)
            tile.adjust(gap, gap, -gap, -gap)
            level = round(_ratio(value, self.low, self.high) * (len(colours) - 1)) if value is not None else None
            colour = colours[level] if level is not None else QColor(self.theme["line"])
            p.setPen(Qt.NoPen)
            p.setBrush(colour)
            p.drawRoundedRect(tile, gap * 2, gap * 2)
            if dy > 23 and dx > 35:
                p.setPen(QColor(self.theme["text"]) if level is None else
                         QColor(palette.accent_ink(colour.name())))
                text = f"{value:.4g}" if value is not None else "—"
                font.setBold(True)
                p.setFont(font)
                p.drawText(tile, Qt.AlignCenter, p.fontMetrics().elidedText(text, Qt.ElideRight, int(tile.width()) - 4))
                font.setBold(False)
                p.setFont(font)
                if dy > 74 and dx > 80:
                    p.drawText(tile.adjusted(8, 6, -8, -6), Qt.AlignTop, f"#{self.rows[i]+1:,}")
            if i == self.index:
                selected = tile
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(self.theme["text"]), 3 if self.hasFocus() else 2))
        p.drawRoundedRect(selected, gap * 2, gap * 2)
        y = area.bottom() + 9
        if any(v is not None for v in self.values):
            for i, colour in enumerate(colours):
                p.fillRect(QRectF(area.center().x() + (i - 4) * 12, y, 11, 10), colour)
            p.drawText(QRectF(area.left(), y - 5, area.width()/2 - 56, 20), Qt.AlignRight | Qt.AlignVCenter, f"{self.low:.4g}")
            p.drawText(QRectF(area.center().x()+56, y - 5, area.width()/2 - 56, 20), Qt.AlignLeft | Qt.AlignVCenter, f"{self.high:.4g}")

    def draw_box(self, p, area, ink, fill):
        lo, q1, median, q3, hi = self.five
        y = area.center().y()
        h = min(28, area.height() / 4)

        def x(value):
            return area.left() + _ratio(value, lo, hi) * area.width()

        p.setPen(QPen(ink, 2))
        p.drawLine(QPointF(x(lo), y), QPointF(x(q1), y))
        p.drawLine(QPointF(x(q3), y), QPointF(x(hi), y))
        p.setBrush(fill)
        p.drawRect(QRectF(x(q1), y - h, x(q3) - x(q1), h * 2))
        for value in (lo, median, hi):
            p.drawLine(QPointF(x(value), y - h), QPointF(x(value), y + h))
        p.setPen(QColor(self.theme["text"]))
        box = self.rect().adjusted(6, 0, -6, -4)
        p.drawText(box, Qt.AlignBottom | Qt.AlignHCenter,
                   p.fontMetrics().elidedText(self.summary, Qt.ElideRight, box.width()))

    def draw_series(self, p, area, ink, fill):
        mode = self.kind.currentText()
        step = area.width() / len(self.rows)

        def position(value):
            return area.bottom() - _ratio(value, self.low, self.high) * area.height()

        zero = position(0)
        ticks = {self.low, self.high}
        if area.top() + 18 < zero < area.bottom() - 18:
            ticks.add(0)
        for value in sorted(ticks):
            y = position(value)
            p.setPen(QColor(self.theme["line"]))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(QColor(self.theme["text"]))
            p.drawText(QRectF(0, y - 10, 55, 20), Qt.AlignRight | Qt.AlignVCenter, f"{value:.3g}")
        if mode in ("Histogram", "Scatter"):
            low, high = self.x_range if self.x_values else (self.edges[0], self.edges[-1])
            bottom = QRectF(area.left(), area.bottom() + 3, area.width(), 20)
            if low == high:
                p.drawText(bottom, Qt.AlignCenter, f"{low:g}")
            else:
                p.drawText(bottom, Qt.AlignLeft, f"{low:g}")
                p.drawText(bottom, Qt.AlignRight, f"{high:g}")
        path = QPainterPath()
        p.setBrush(ink)
        p.setPen(Qt.NoPen)
        for i, value in enumerate(self.values):
            if value is None:
                continue
            point = self.point(area, i)
            x, y = point.x(), point.y()
            if mode in ("Bars", "Histogram"):
                if mode == "Histogram" and not value:
                    continue
                width = min(56, max(1, step * (0.95 if mode == "Histogram" else 0.78)))
                p.fillRect(QRectF(x - width / 2, min(zero, y), width, max(1, abs(zero - y))), ink)
            elif mode == "Scatter":
                p.drawEllipse(point, 3, 3)
            else:
                if not i or self.values[i - 1] is None:
                    path.moveTo(x, zero if mode == "Area" else y)
                path.lineTo(point)
                if mode == "Area" and (i == len(self.values) - 1 or self.values[i + 1] is None):
                    path.lineTo(x, zero)
                if step >= 8:
                    p.drawEllipse(point, 2.5, 2.5)
        # Wide antialiased joins are costly when many segments share each pixel.
        dense = step < 1 and mode in ("Line", "Area")
        if dense:
            p.setRenderHint(QPainter.Antialiasing, False)
        if mode == "Area":
            p.fillPath(path, fill)
        p.strokePath(path, QPen(ink, 0 if dense else 2))
        p.setRenderHint(QPainter.Antialiasing)


class NumericItem(QTableWidgetItem):
    def __lt__(self, other):
        left, right = _number(self.text()), _number(other.text())
        if left is None or right is None:
            return self.text().casefold() < other.text().casefold() if left is right else right is None
        return left < right


class Cells(QStyledItemDelegate):
    def __init__(self, table, columns, settings):
        super().__init__(table)
        self.columns = columns
        self.ranges = {}
        self.numbers = settings["data_numbers"]
        self.colour = {"blue": "#399ae8", "amber": palette.AMBER, "violet": "#aa76ff"}.get(
            settings["data_colours"]
        )
        self.hints = settings.get("colour_hints") == "on"

    def initStyleOption(self, style, index):
        super().initStyleOption(style, index)
        column = index.column()
        if not style.text.strip() or (
            getattr(self, "database", False) and style.text == "NULL"
        ):
            if self.colour:
                style.backgroundBrush = QBrush(QColor("#55" + palette.SCARLET[1:]))
                if self.hints:
                    style.text = "∅"
            return
        if column >= len(self.columns):
            return
        stats = self.columns[column]
        if stats.get("type") not in ("Decimal", "Integer"):
            return
        n = _number(style.text)
        if n is None:
            return
        if self.numbers == "grouped":
            style.text = (
                f"{int(style.text):,}"
                if style.text.lstrip("+-").isdigit() and style.text.isascii()
                else f"{n:,}"
            )
        elif self.numbers == "scientific":
            style.text = f"{n:.4e}"
        if self.colour:
            low, high = self.ranges.get(column, (stats["min"], stats["max"]))
            if low <= n <= high:
                ratio = (n - low) / (high - low) if high > low else 1
                if math.isfinite(ratio):
                    color = QColor(self.colour)
                    color.setAlpha(28 + round(80 * ratio))
                    style.backgroundBrush = QBrush(color)


class Frozen(QTableView):
    """Overlay pinned columns from the same model, including filtered rows."""

    def __init__(self, table):
        super().__init__(table)
        self.table = table
        self.setObjectName("frozenColumns")
        self.setShowGrid(table.showGrid())
        self.setAccessibleName("Frozen Columns")
        self.setFocusPolicy(Qt.NoFocus)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setFrameShape(QTableView.NoFrame)
        self.findChild(QAbstractButton).setAccessibleName("Row Numbers")
        self.setModel(table.model())
        self.setSelectionModel(table.selectionModel())
        self.setItemDelegate(table.itemDelegate())
        self.verticalHeader().hide()
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(table.verticalScrollMode())
        self.verticalScrollBar().valueChanged.connect(
            table.verticalScrollBar().setValue
        )
        table.verticalScrollBar().valueChanged.connect(
            self.verticalScrollBar().setValue
        )
        self.verticalHeader().setDefaultSectionSize(
            table.verticalHeader().defaultSectionSize()
        )
        table.verticalHeader().sectionResized.connect(
            lambda i, old, new: self.setRowHeight(i, new)
        )
        header = table.horizontalHeader()
        if isinstance(header, views.StatHeader):
            self.setHorizontalHeader(
                views.StatHeader(header.theme, header.names, header.stats, self)
            )
        self.horizontalHeader().setStretchLastSection(False)
        self.horizontalHeader().sectionClicked.connect(header.sectionClicked.emit)
        self.count = 0
        header.sectionResized.connect(self.position)
        table.viewport().installEventFilter(self)
        self.hide()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize:
            self.position()
        return False

    def pin(self, count):
        self.count = count
        if count:
            for c in range(self.model().columnCount()):
                self.setColumnHidden(c, c >= count or self.table.isColumnHidden(c))
            for r in range(self.model().rowCount()):
                self.setRowHidden(r, self.table.isRowHidden(r))
                if not self.table.isRowHidden(r) and self.rowHeight(
                    r
                ) != self.table.rowHeight(r):
                    self.setRowHeight(r, self.table.rowHeight(r))
            self.position()
        self.setVisible(count > 0)

    def position(self):
        if not self.count:
            return
        table = self.table
        width = 0
        for c in range(self.count):
            self.setColumnWidth(c, table.columnWidth(c))
            width += table.columnWidth(c)
        rect = table.viewport().geometry()
        height = table.horizontalHeader().height()
        self.horizontalHeader().setFixedHeight(height)
        self.setGeometry(
            rect.x(),
            rect.y() - height,
            min(width, rect.width() * 2 // 3),
            rect.height() + height,
        )
        self.verticalScrollBar().setValue(table.verticalScrollBar().value())
        self.raise_()


def decorate(table, columns, settings):
    if columns is None:
        # Database metadata doesn't specify which SQLite cells are actually numeric.
        columns = []
        for col in range(table.columnCount()):
            values = [
                table.item(r, col).text()
                for r in range(table.rowCount())
                if table.item(r, col)
            ]
            numbers = [_number(v) for v in values if v not in ("", "NULL")]
            if numbers and None not in numbers:
                columns.append(
                    {"type": "Decimal", "min": min(numbers), "max": max(numbers)}
                )
            else:
                columns.append({})
        database = True
    else:
        database = False
    delegate = Cells(table, columns, settings)
    delegate.database = database
    table.setItemDelegate(delegate)
    table.standard_height = table.verticalHeader().defaultSectionSize()
    table.density = 1
    table.frozen = Frozen(table)
    table.frozen.pin(min(settings["data_freeze"], max(0, table.columnCount() - 1)))


def table_controls(inspector, table, col=0):
    def density(index):
        table.density = index
        minimum = table.fontMetrics().height() + 4
        height = max(minimum, table.standard_height + (-6, 0, 10)[index])
        for view in (table.frozen, table):
            view.verticalHeader().setMinimumSectionSize(minimum)
            view.verticalHeader().setDefaultSectionSize(height)
        table.frozen.position()

    def toggle(column, show):
        table.setColumnHidden(column, not show)
        table.frozen.pin(table.frozen.count)
        if not show and table.currentColumn() == column:
            other = next(c for c in range(table.columnCount()) if not table.isColumnHidden(c))
            table.setCurrentCell(table.currentRow(), other)

    def columns():
        menu.clear()
        visible = table.columnCount() - table.horizontalHeader().hiddenSectionCount()
        for i in range(table.columnCount()):
            name = table.horizontalHeaderItem(i).text() or f"Column {i + 1}"
            action = menu.addAction(name.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(not table.isColumnHidden(i))
            action.setEnabled(visible > 1 or not action.isChecked())
            action.triggered.connect(lambda checked, c=i: toggle(c, checked))

    inspector.switch("Row Density", ("Compact", "Normal", "Large"), density, table.density)
    if table.columnCount() > 1:
        button = inspector._add(action_ui.button("Columns", inspector.theme, "settings-2"))
        button.setToolTip("Choose visible columns")
        button.setProperty("popup", True)
        menu = QMenu(button)
        menu.aboutToShow.connect(columns)
        button.setMenu(menu)

    delegate = table.itemDelegate()
    table.trace = None
    if table.columnCount() > 1:
        row = QSpinBox()
        row.setRange(0, min(table.columnCount() - 1, 3))
        row.setObjectName("freezeCount")
        row.setAlignment(Qt.AlignCenter)
        row.setAccessibleName("Frozen Columns")
        row.setValue(table.frozen.count)
        row.valueChanged.connect(table.frozen.pin)
        inspector._row(QLabel("Frozen Columns"), row)
    if delegate.database:
        numeric = [i for i, stat in enumerate(delegate.columns) if "min" in stat]
        if not numeric:
            return
        col = numeric[0]
    if not 0 <= col < len(delegate.columns):
        return
    stats = delegate.columns[col]
    if not delegate.database and stats.get("type") in ("Integer", "Decimal"):
        table.trace = inspector._add(ColumnTrace(table, col, inspector.theme))
    if delegate.colour and stats.get("type") in ("Integer", "Decimal"):
        low, high = stats["min"], stats["max"]
        inputs = []
        if delegate.database:
            inspector.section("Highlight Range", hint="Set lower and upper bounds for a numeric column",
                              collapsed=True)
            fields = inspector._add(QComboBox())
            fields.setAccessibleName("Highlight Column")
            for i in numeric:
                fields.addItem(table.horizontalHeaderItem(i).text(), i)
        for i, label in enumerate(("Minimum", "Maximum")):
            field = QLineEdit()
            field.setObjectName("range" + label)
            field.setAccessibleName("Highlight " + label)
            field.setPlaceholderText(str((low, high)[i]))
            if col in delegate.ranges:
                field.setText(str(delegate.ranges[col][i]))
            inputs.append(field)
            inspector._row(QLabel("Highlight " + label), field)

        def update():
            values = [
                _number(field.text()) if field.text() else fallback
                for field, fallback in zip(inputs, (low, high))
            ]
            if None not in values:
                delegate.ranges[col] = values
                table.viewport().update()
                table.frozen.viewport().update()

        for field in inputs:
            field.textChanged.connect(update)
        if delegate.database:

            def switch():
                nonlocal col, low, high
                col = fields.currentData()
                low, high = (delegate.columns[col][k] for k in ("min", "max"))
                for i, field in enumerate(inputs):
                    field.blockSignals(True)
                    field.setText(
                        str(delegate.ranges[col][i]) if col in delegate.ranges else ""
                    )
                    field.setPlaceholderText(str((low, high)[i]))
                    field.blockSignals(False)

            fields.currentIndexChanged.connect(switch)
            table.currentCellChanged.connect(
                lambda r, c, *_: (
                    fields.setCurrentIndex(numeric.index(c)) if c in numeric else None
                )
            )


class ColumnChip(action_ui.FramedButton):
    def initStyleOption(self, option):
        super().initStyleOption(option)
        # Keep the full button text for accessibility while the layout draws both cells.
        option.text = ""


def column_types(inspector, table, columns):
    """A chip for each column, saying what it holds; pressing one goes to it."""
    if len(columns) < 2:
        return

    def go(column):
        table.showColumn(column)
        table.setCurrentCell(max(table.currentRow(), 0), column)

    inspector.section("Column Types")
    # shortcut: the first 30 columns, a wider table has the header and Columns menu for the rest.
    for column, stats in enumerate(columns[:30]):
        name = table.horizontalHeaderItem(column).text() or f"Column {column + 1}"
        kind = stats.get("type") or "Text"
        nulls = stats.get("empty", stats.get("nulls"))
        if isinstance(nulls, int) and nulls > 0:
            kind += f" · {views.plural(nulls, 'null')}"
        chip = ColumnChip(f"{name} · {kind}".replace("&", "&&"), objectName="typeChip",
                          checkable=True, tint=False)
        chip.setToolTip(html.escape(f"{name} · {kind}"))
        row = QHBoxLayout(chip)
        row.setContentsMargins(8, 3, 8, 3)
        label = QLabel(name, textFormat=Qt.PlainText)
        label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(label, 1)
        row.addWidget(views.Badge(kind))
        chip.setChecked(column == table.currentColumn())
        chip.clicked.connect(lambda _=False, c=column: go(c))
        inspector._add(chip)
    column_trends(inspector, table, columns)


def column_trends(inspector, table, columns):
    """A tiny line for each number column, down the rows shown."""
    drawn = 0
    for column, stats in enumerate(columns[:30]):
        if stats.get("type") not in ("Integer", "Decimal") or drawn == 6:
            continue
        values = []
        for row in range(min(table.rowCount(), 500)):
            item = table.item(row, column)
            try:
                values.append(float(item.text().replace(",", "")))
            except (AttributeError, ValueError):
                continue
        if len(values) < 3:
            continue
        step = max(1, len(values) // 60)
        name = table.horizontalHeaderItem(column).text() or f"Column {column + 1}"
        inspector._section_layout.addSpacing(8)
        inspector.note(f"{name}, row by row")
        inspector._add(gauges.Trend(values[::step], inspector.theme, f"{name} across {len(values):,} rows",
                                    "columnTrend", 24))
        drawn += 1


def column_distribution(inspector, table, col, stats):
    hist = stats.get("hist") or []
    if stats.get("type") in ("Integer", "Decimal") and hist:
        inspector._add(gauges.Histogram(hist, stats["min"], stats["max"], inspector.theme))
        return
    top = stats.get("top", [])
    if top:
        hist = [n for _, n in top]
    if not hist:
        return
    if len(hist) > 1 and top and max(hist) == 1:
        inspector.note("All values are unique.")  # a bar per value would only repeat "1"
        return

    def next_match(value):
        for offset in range(1, table.rowCount() + 1):
            index = (table.currentRow() + offset) % table.rowCount()
            cell = table.item(index, col)
            if cell and not table.isRowHidden(index) and cell.text() == value:
                table.setCurrentItem(cell)
                table.scrollToItem(cell)
                break

    button = inspector._add(action_ui.FramedButton("Distribution", objectName="distribution", checkable=True))
    button.setToolTip("Show or hide the most common values" if top else "Show or hide numeric bins")
    panel = inspector._add(QWidget(objectName="distributionBars"))
    lay = QVBoxLayout(panel)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(2)
    peak = max(hist) or 1
    for i, count in enumerate(hist[:20]):
        label = str(top[i][0]) if top else f"Bin {i + 1}"
        if not top and stats.get("type") in ("Integer", "Decimal"):
            lo, hi = stats["min"], stats["max"]
            label = f"{lo + (hi - lo) * i / len(hist):.3g}–{lo + (hi - lo) * (i + 1) / len(hist):.3g}"
        action = (lambda value=label: next_match(value)) if top else None
        colour = views.FIRE_RAMP[min(i, len(views.FIRE_RAMP) - 1)]
        row, _ = inspector.meter_row(label, f"{count:,}", count / peak, colour=colour, action=action, dot=True)
        lay.addWidget(row)

    def show_distribution(opened):
        panel.setVisible(opened)
        button.setIcon(palette.icon("chevron-down" if opened else "chevron-right", inspector.theme["text"]))

    button.setChecked(bool(top))
    button.toggled.connect(show_distribution)
    show_distribution(button.isChecked())


def model_controls(shell, mesh, doc, settings):
    import base64

    from PySide6.QtGui import QImage, QPixmap

    from qv.desktop import config

    inspector = shell.inspector
    inspector.section("Environment")

    def picker(key, name, title):
        box = QComboBox()
        box.setObjectName(name)
        box.setAccessibleName(title)
        for choice in config._CHOICES[key]:
            box.addItem(choice.title(), choice)
        box.setCurrentIndex(box.findData(settings[key]))
        inspector._row(QLabel(title), box)
        return box

    bg = picker("model_background", "modelBackground", "Background")
    if not mesh.points:
        light = picker("model_light", "modelLight", "Lighting")

        def illuminate():
            mesh.light = light.currentData()
            mesh.lit = mesh.light != "unlit"
            mesh.update()

        light.currentIndexChanged.connect(illuminate)
        illuminate()

    def background():
        mesh.background = bg.currentData()
        mesh.update()

    bg.currentIndexChanged.connect(background)
    background()

    materials = doc.get("materials", [])[:100]
    if materials:
        inspector.section("Materials")
        picker = QComboBox()
        picker.setAccessibleName("Material")
        picker.setObjectName("materialPicker")
        for label, colour in materials:
            picker.addItem(label[:100], colour)
        inspector._add(picker)
        swatch = inspector._add(QLabel())

        def choose():
            color = QColor(picker.currentData() or "")
            swatch.setText(
                color.name().upper() if color.isValid() else "No embedded colour"
            )
            views.set_theme_style(swatch,
                f"border-left: 14px solid {color.name()}; padding-left: 6px;"
                if color.isValid()
                else "", inspector.theme
            )

        picker.currentIndexChanged.connect(choose)
        choose()

    textures = doc.get("textures", [])[:8]
    if textures:
        inspector.section("Textures")
        box = QComboBox()
        box.setAccessibleName("Texture")
        box.setObjectName("texturePicker")
        pixmaps = []
        for name, info, *sample in textures:
            pix = QPixmap()
            if sample:
                width, height, encoded = sample
                if not (
                    type(width) is int
                    and 0 < width <= 200
                    and type(height) is int
                    and 0 < height <= 160
                ):
                    raise ValueError("Invalid texture dimensions")
                pixels = base64.b64decode(encoded, validate=True)
                if len(pixels) != width * height * 4:
                    raise ValueError("Invalid texture")
                pix = QPixmap.fromImage(
                    QImage(pixels, width, height, QImage.Format_RGBA8888).copy()
                )
            pixmaps.append(pix)
            box.addItem(f"{name} · {info}")
        inspector._add(box)
        label = inspector._add(QLabel())
        label.setObjectName("textureSample")
        label.setAlignment(Qt.AlignCenter)

        def display(i):
            label.setPixmap(pixmaps[i])
            label.setAccessibleName(box.itemText(i))

        box.currentIndexChanged.connect(display)
        display(0)
