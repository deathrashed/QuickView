"""A drill-down view of the bounded folder scan."""

import html
import os

from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QHeaderView, QTreeWidget, QTreeWidgetItem, QWidget

from qv.desktop.theme import _mix, accent_ink
from qv.preview.views import CATEGORY_COLOUR, category_of, human_size, mark, plural


class Sunburst(QWidget):
    def __init__(self, open_child, theme, *, icicle=False):
        super().__init__()
        self.open_child = open_child
        self.theme = theme
        self.icicle = icicle
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Folder Size by Level")
        self.setMouseTracking(True)
        self.legend = QTreeWidget(self)
        self.legend.setTextElideMode(Qt.ElideMiddle)
        self.legend_rows = {}
        self.legend.setHeaderLabels(["Largest Items", "Size", "Share"])
        self.legend.setRootIsDecorated(False)
        self.legend.header().setStretchLastSection(False)
        self.legend.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.legend.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.legend.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.legend.setMouseTracking(True)
        self.legend.viewport().installEventFilter(self)
        self.legend.itemEntered.connect(lambda item, _: self.highlight(item.text(0)))
        self.legend.itemActivated.connect(lambda item, _: open_child(item.text(0)))
        self.legend.currentItemChanged.connect(
            lambda item, _: self.highlight(item.text(0) if item else None)
        )
        self.total = None
        self.focused = None
        self.arcs = []

    def set_sizes(self, sizes, levels):
        self.arcs.clear()
        self.total = sum(sizes.values())
        self.sizes = sizes
        self.levels = levels
        self.rows = sorted(sizes.items(), key=lambda row: -row[1])
        self.depth = 1 + max(map(len, levels), default=0)
        self.highlight(None)
        self.legend_rows.clear()
        self.legend.clear()
        self.key = {}
        for index, (name, size) in enumerate(self.rows[:200]):
            kind = self.kind((name,))
            share = size * 100 / max(1, self.total)
            item = QTreeWidgetItem(
                self.legend, [name, human_size(size), f"{share:.1f}%"]
            )
            self.legend_rows[name] = item
            tile = QPixmap(10, 10)
            tile.fill(self.tile_colour(index))
            with QPainter(tile) as painter:
                painter.fillRect(0, 0, 10, 3, self.colour(kind))
            item.setIcon(0, QIcon(tile))
            for col in (1, 2):
                item.setTextAlignment(col, Qt.AlignRight | Qt.AlignVCenter)
            item.setToolTip(0, f"{html.escape(name)} · {kind} · {share:.2f}%")
        self.update()

    def kind(self, parts):
        if parts in self.levels:
            return "Folder"
        from qv.app.window import _guess_mime

        return category_of(parts[-1], _guess_mime(parts[-1]))

    def colour(self, kind):
        return QColor(mark(CATEGORY_COLOUR["Folders" if kind == "Folder" else kind], self.theme))

    def tile_colour(self, index):
        weights = (0.23, 0.10, 0.31, 0.16, 0.27)
        return _mix(QColor(self.theme["bg"]), QColor(self.theme["text"]), weights[index % len(weights)])

    def highlight(self, name):
        previous = self.legend_rows.get((self.focused or "").partition(os.sep)[0])
        current = self.legend_rows.get((name or "").partition(os.sep)[0])
        if previous is not current:
            for column in range(self.legend.columnCount()):
                if previous:
                    previous.setBackground(column, QBrush())
                if current:
                    current.setBackground(column, QColor(self.theme["tree_hover"]))
        self.focused = name
        if name and self.total:
            *parents, leaf = name.split(os.sep)
            size = (self.levels[tuple(parents)] if parents else self.sizes)[leaf]
            self.focused_size = size
            self.setAccessibleDescription(f"{name}   ·   {human_size(size)}   ·   {size * 100 / self.total:.1f}%")
        elif self.total:
            self.setAccessibleDescription(
                f"{plural(len(self.rows), 'item')}   ·   {plural(self.depth, 'level')}   ·   Select an item to open"
            )
        else:
            self.setAccessibleDescription("")
        self.update()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Leave:
            item = self.legend.currentItem() if self.legend.hasFocus() else None
            self.highlight(item.text(0) if item else None)
        return super().eventFilter(watched, event)

    def event(self, event):
        if event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress) and self.arcs:
            key = event.key()
            if key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down, Qt.Key_Return, Qt.Key_Enter):
                event.accept()
                if event.type() == QEvent.ShortcutOverride:
                    return True
                names = [name for _, name, _ in self.arcs]
                if self.focused not in names:
                    self.highlight(names[0])
                elif key in (Qt.Key_Return, Qt.Key_Enter):
                    self.open_child(self.focused)
                elif key == Qt.Key_Up:
                    self.highlight(os.path.dirname(self.focused) or self.focused)
                elif key == Qt.Key_Down:
                    self.highlight(next((n for n in names if os.path.dirname(n) == self.focused), self.focused))
                else:
                    parent = os.path.dirname(self.focused)
                    peers = [n for n in names if os.path.dirname(n) == parent]
                    index = peers.index(self.focused) + (1 if key == Qt.Key_Right else -1)
                    self.highlight(peers[index % len(peers)])
                return True
        return super().event(event)

    def paintEvent(self, event):
        area = QRectF(self.rect())
        area.adjust(0, 40, 0, -56)
        centre = area.center()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor(self.theme["text"]))
        self.arcs.clear()
        if not self.total:
            p.drawText(
                area,
                Qt.AlignCenter,
                "Counting…" if self.total is None else "No files with content",
            )
            p.end()
            return
        radius = min(area.width(), area.height()) * 0.46
        hub = max(32, radius * 0.26)
        step = max(1, (radius - hub) / self.depth)
        if self.icicle:
            area.adjust(12, 0, -12, 0)
            step = area.height() / self.depth

        def ring(depth):
            r = hub + step * depth
            return QRectF(centre.x() - r, centre.y() - r, r * 2, r * 2)

        def draw(rows, parent, start):
            depth = len(parent)
            for index, (name, size) in enumerate(rows):
                span = size * 360 / self.total
                if span >= 0.35:
                    parts = (*parent, name)
                    relative = os.path.join(*parts)
                    kind = self.kind(parts)
                    base = self.colour(kind)
                    self.key[kind] = base
                    arc = QPainterPath()
                    if self.icicle:
                        arc.addRect(area.left() + (90 - start) * area.width() / 360,
                                    area.top() + depth * step, area.width() * span / 360, step)
                    else:
                        arc.arcMoveTo(ring(depth), start)
                        arc.arcTo(ring(depth), start, -span)
                        arc.arcTo(ring(depth + 1), start - span, span)
                        arc.closeSubpath()
                    p.setPen(QPen(QColor(self.theme["bg"]), 1))
                    p.setBrush(self.tile_colour(index))
                    p.setOpacity(
                        1
                        if not self.focused
                        or relative == self.focused
                        or relative.startswith(self.focused + os.sep)
                        or self.focused.startswith(relative + os.sep)
                        else 0.34
                    )
                    p.drawPath(arc)
                    p.save()
                    p.setClipPath(arc)
                    if self.icicle:
                        strip = arc.boundingRect()
                        strip.setHeight(min(5, step * 0.16))
                        p.fillRect(strip, base)
                    else:
                        p.setPen(QPen(base, min(10, step * 0.32)))
                        p.drawArc(ring(depth + 1), round(start * 16), -round(span * 16))
                    p.restore()
                    self.arcs.append((arc, relative, size))
                    label = None
                    if self.icicle and step > 36 and arc.boundingRect().width() > 48:
                        label = arc.boundingRect().adjusted(5, 0, -5, 0)
                    elif not self.icicle and span >= 42 and step > 46 and depth < 3:
                        import math

                        mid = math.radians(start - span / 2)
                        r = hub + step * (depth + 0.5)
                        width = min(step * 0.87, r * math.radians(span) * 0.7, 156)
                        label = QRectF(
                            centre.x() + r * math.cos(mid) - width / 2,
                            centre.y() - r * math.sin(mid) - 17,
                            width,
                            34,
                        )
                    if label is not None:
                        p.save()
                        p.setClipPath(arc)
                        ink = self.theme["text"] if p.opacity() < 1 else accent_ink(p.brush().color().name())
                        p.setOpacity(1)
                        p.setPen(QColor(ink))
                        p.drawText(
                            label,
                            Qt.AlignCenter,
                            p.fontMetrics().elidedText(name, Qt.ElideMiddle, int(label.width()))
                            + f"\n{span / 3.6:.1f}%",
                        )
                        p.restore()
                    if parts in self.levels:
                        draw(
                            sorted(self.levels[parts].items(), key=lambda row: -row[1]),
                            parts,
                            start,
                        )
                start -= span

        draw(self.rows, (), 90)
        p.setOpacity(1)
        if self.focused:
            for arc, name, _ in self.arcs:
                if name == self.focused:
                    p.strokePath(arc, QPen(QColor(self.theme["ring"]), 1.5))
                    break
        p.setPen(QColor(self.theme["text"]))
        if not self.icicle:
            size = self.focused_size if self.focused else self.total
            p.drawText(area, Qt.AlignCenter, human_size(size).replace(" ", "\n"))
        p.drawText(
            QRectF(8, 4, self.width() - 16, 32),
            Qt.AlignCenter,
            p.fontMetrics().elidedText(
                self.accessibleDescription(), Qt.ElideMiddle, max(1, self.width() - 20)
            ),
        )
        x, y = 14, self.height() - 45
        for name, colour in self.key.items():
            width = p.fontMetrics().horizontalAdvance(name) + 30
            if x + width > self.width():
                x, y = 14, y + 20
            p.setPen(Qt.NoPen)
            p.setBrush(colour)
            p.drawEllipse(QRectF(x, y + 4, 10, 10))
            p.setPen(QColor(self.theme["text"]))
            p.drawText(QRectF(x + 15, y, width - 15, 18), Qt.AlignVCenter, name)
            x += width
        p.end()

    def hit(self, event):
        return next(
            ((name, n) for arc, name, n in self.arcs if arc.contains(event.position())),
            (None, 0),
        )

    def mouseMoveEvent(self, event):
        name, n = self.hit(event)
        self.highlight(name)
        self.setCursor(Qt.PointingHandCursor if name else Qt.ArrowCursor)
        self.setToolTip(
            f"{html.escape(name)} · {human_size(n)} · {n * 100 / self.total:.1f}%"
            if name
            else ""
        )

    def leaveEvent(self, event):
        self.highlight(None)

    def mouseReleaseEvent(self, event):
        name, _ = self.hit(event)
        if name and event.button() == Qt.LeftButton:
            self.open_child(name)
