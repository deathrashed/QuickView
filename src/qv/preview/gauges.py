"""Small painted pictures for the sidebar."""

import math
import re
from html import unescape

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget


class Gauge(QWidget):
    """A value on a track with named marks, such as a line length against 80 columns."""

    def __init__(self, value, marks, theme, name):
        super().__init__(objectName="lineGauge")
        self.value, self.marks, self.colours = value, tuple(marks), theme
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setFixedHeight(28)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        top = max(self.value, self.marks[-1]) * 1.05
        width = self.width()
        for colour, amount in ((self.colours["line"], top), (self.colours["active"], self.value)):
            p.setBrush(QColor(colour))
            p.drawRoundedRect(QRectF(0, 4, width * amount / top, 7), 3.5, 3.5)
        font = p.font()
        font.setPixelSize(10)
        p.setFont(font)
        for mark in self.marks:
            x = width * mark / top
            p.fillRect(QRectF(x - 1, 1, 2, 13), QColor(self.colours["text_faint"]))
            p.setPen(QColor(self.colours["text_faint"]))
            p.drawText(QRectF(x - 20, 15, 40, 12), Qt.AlignHCenter, str(mark))


class Histogram(QWidget):
    """How a number column's values spread from its lowest to its highest."""

    def __init__(self, counts, low, high, theme):
        super().__init__(objectName="histogram")
        self.counts, self.low, self.high, self.colours = list(counts), low, high, theme
        self.setFixedHeight(70)
        self.setMouseTracking(True)
        self.setAccessibleName(f"Histogram of {sum(self.counts):,} values from {low:g} to {high:g}")

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.colours["active"]))
        slot, peak = self.width() / len(self.counts), max(self.counts) or 1
        for index, count in enumerate(self.counts):
            tall = max(2, 52 * count / peak) if count else 0
            p.drawRoundedRect(QRectF(index * slot, 54 - tall, max(slot - 2, 1), tall), 2, 2)
        p.setPen(QColor(self.colours["text_faint"]))
        font = p.font()
        font.setPixelSize(10)
        p.setFont(font)
        p.drawText(QRectF(0, 56, self.width(), 13), Qt.AlignLeft, f"{self.low:g}")
        p.drawText(QRectF(0, 56, self.width(), 13), Qt.AlignRight, f"{self.high:g}")

    def mouseMoveEvent(self, event):
        index = min(int(event.position().x() * len(self.counts) / max(self.width(), 1)), len(self.counts) - 1)
        step = (self.high - self.low) / len(self.counts)
        self.setToolTip(f"{self.low + step * index:.3g} – {self.low + step * (index + 1):.3g}: {self.counts[index]:,}")


class Frame(QWidget):
    """A rectangle in the picture's proportions."""

    def __init__(self, width, height, theme):
        super().__init__(objectName="shape")
        self.ratio, self.colours = width / height, theme
        common = math.gcd(width, height)
        short = (width // common, height // common)
        self.text = f"{short[0]}:{short[1]}" if max(short) <= 32 else f"{self.ratio:.2f}:1"
        way = "square" if width == height else "landscape" if width > height else "portrait"
        self.setAccessibleName(f"{self.text} {way}, {width} by {height}")
        self.setToolTip(self.accessibleName())
        self.setFixedHeight(70)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        high = min(64.0, self.width() * .8 / self.ratio)
        wide = high * self.ratio
        frame = QRectF((self.width() - wide) / 2, (70 - high) / 2, wide, high)
        p.setPen(QPen(QColor(self.colours["active"]), 2))
        p.drawRoundedRect(frame, 4, 4)
        p.setPen(QColor(self.colours["text_bright"]))
        p.drawText(QRectF(0, 0, self.width(), 70), Qt.AlignCenter, self.text)


class Activity(QWidget):
    """A square a day for the last twelve weeks, brighter the more files changed."""

    CELL = 13

    def __init__(self, counts, theme):
        super().__init__(objectName="activityGrid")
        self.counts, self.colours = list(counts), theme
        self.setFixedHeight(7 * self.CELL)
        self.setMouseTracking(True)
        total = sum(self.counts)
        self.setAccessibleName(f"{total:,} file{'' if total == 1 else 's'} changed in the last 12 weeks")

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        peak = max(self.counts) or 1
        for days, count in enumerate(self.counts):
            colour = QColor(self.colours["active" if count else "line"])
            if count:
                colour.setAlphaF(.35 + .65 * count / peak)
            p.setBrush(colour)
            week, day = divmod(days, 7)  # newest week on the right
            p.drawRoundedRect(QRectF((11 - week) * self.CELL, (6 - day) * self.CELL, 11, 11), 2, 2)

    def mouseMoveEvent(self, event):
        week, day = 11 - int(event.position().x() // self.CELL), 6 - int(event.position().y() // self.CELL)
        days = week * 7 + day
        if 0 <= week < 12 and 0 <= day < 7:
            count = self.counts[days]
            when = "Today" if not days else "Yesterday" if days == 1 else f"{days} days ago"
            self.setToolTip(f"{when}: {count:,} file{'' if count == 1 else 's'}")


def tiles(rect, rows):
    """Split rect in two, again and again, giving each (size, key) row its share."""
    if rect.isEmpty():
        return
    if len(rows) == 1:
        yield rect, *rows[0]
        return
    total = sum(n for n, _ in rows)
    partial = 0
    # The last row can outweigh all the others combined.
    for i, (n, _) in enumerate(rows[:-1], 1):
        partial += n
        if 2 * partial >= total:
            break
    first, second = QRect(rect), QRect(rect)
    if rect.width() >= rect.height():
        first.setWidth(round(rect.width() * partial / total))
        second.setLeft(first.right() + 1)
    else:
        first.setHeight(round(rect.height() * partial / total))
        second.setTop(first.bottom() + 1)
    yield from tiles(first, rows[:i])
    yield from tiles(second, rows[i:])


def section_words(html):
    """(heading, words under it) for each heading in rendered Markdown."""
    def plain(part):
        return unescape(re.sub(r"<[^>]+>", " ", part))

    parts = re.split(r"<h[1-6][^>]*>(.*?)</h[1-6]>", html, flags=re.DOTALL)
    return [(" ".join(plain(title).split()), len(plain(body).split()))
            for title, body in zip(parts[1::2], parts[2::2])]


class Blocks(QWidget):
    """A breakdown as a treemap: rows of (label, amount, shown, colour)."""

    def __init__(self, rows, theme):
        super().__init__(objectName="shareBlocks")
        self.rows, self.colours, self.shown = rows, theme, []
        self.setFixedHeight(96)
        self.setMouseTracking(True)
        self.setAccessibleName(" · ".join(f"{label} {value}" for label, _, value, _ in rows))

    def paintEvent(self, _event):
        p = QPainter(self)
        ranked = sorted(((r[1], i) for i, r in enumerate(self.rows) if r[1] > 0), reverse=True)
        self.shown = []
        for rect, _size, index in tiles(self.rect(), ranked):
            label, _, value, colour = self.rows[index]
            tile = rect.adjusted(1, 1, -1, -1)
            p.fillRect(tile, QColor(colour))
            self.shown.append((tile, f"{label} · {value}"))
            if tile.width() > 44 and tile.height() > 18:
                p.setPen(QColor("#151515"))
                p.drawText(tile.adjusted(5, 2, -3, -2), Qt.AlignLeft | Qt.AlignTop,
                           p.fontMetrics().elidedText(label.partition("  ·  ")[0], Qt.ElideRight, tile.width() - 8))

    def mouseMoveEvent(self, event):
        point = event.position().toPoint()
        self.setToolTip(next((text for rect, text in self.shown if rect.contains(point)), ""))


class RangeSlider(QWidget):
    """Two handles over sorted values, drawn as a skyline; changed gets (low, high), or None for all."""

    BARS = 48

    def __init__(self, values, shown, theme, changed, picked=None):
        super().__init__(objectName="rangeSlider")
        self.values, self.shown, self.colours, self.changed = values, shown, theme, changed
        self.low, self.high, self.handle = 0, len(values) - 1, 0
        if picked:
            self.low = next((i for i, v in enumerate(values) if v >= picked[0]), 0)
            self.high = max((i for i, v in enumerate(values) if v <= picked[1]), default=self.high)
        self.setFixedHeight(72)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Drag a handle. Left and Right move it, Up and Down swap handles.")
        self._describe()

    def picked(self):
        return self.values[self.low], self.values[self.high]

    def reset(self):
        self.low, self.high = 0, len(self.values) - 1
        self._describe()

    def _describe(self):
        low, high = self.picked()
        self.setAccessibleName(f"Range {self.shown(low)} to {self.shown(high)}")
        self.update()

    def _set(self, index):
        low, high = (min(index, self.high), self.high) if self.handle == 0 else (self.low, max(index, self.low))
        if (low, high) != (self.low, self.high):
            self.low, self.high = low, high
            self._describe()
            return True
        return False

    def _report(self):
        full = self.low == 0 and self.high == len(self.values) - 1
        self.changed(None if full else self.picked())

    def _x(self, index):
        return 7 + (self.width() - 14) * index / max(len(self.values) - 1, 1)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        lit, dim = QColor(self.colours["active"]), QColor(self.colours["line"])
        count = min(self.BARS, len(self.values))
        floor, top = self.values[0], self.values[-1] - self.values[0] or 1
        for bar in range(count):
            index = bar * (len(self.values) - 1) // max(count - 1, 1)
            tall = 4 + 26 * ((self.values[index] - floor) / top) ** .5
            p.setBrush(lit if self.low <= index <= self.high else dim)
            p.drawRoundedRect(QRectF(bar * self.width() / count, 34 - tall, max(self.width() / count - 2, 2), tall), 2, 2)
        p.setBrush(dim)
        p.drawRoundedRect(QRectF(7, 43, self.width() - 14, 4), 2, 2)
        p.setBrush(lit)
        p.drawRoundedRect(QRectF(self._x(self.low), 43, self._x(self.high) - self._x(self.low), 4), 2, 2)
        for which, index in enumerate((self.low, self.high)):
            p.setBrush(QColor(self.colours["text_bright"]))
            p.setPen(QPen(lit, 2) if self.hasFocus() and which == self.handle else Qt.NoPen)
            p.drawEllipse(QRectF(self._x(index) - 6, 39, 12, 12))
        p.setPen(QColor(self.colours["text_faint"]))
        font = p.font()
        font.setPixelSize(10)
        p.setFont(font)
        low, high = self.picked()
        p.drawText(QRectF(0, 56, self.width(), 14), Qt.AlignLeft, self.shown(low))
        p.drawText(QRectF(0, 56, self.width(), 14), Qt.AlignRight, self.shown(high))

    def _at(self, event):
        return round((event.position().x() - 7) / max(self.width() - 14, 1) * (len(self.values) - 1))

    def mousePressEvent(self, event):
        index = self._at(event)
        self.handle = int(abs(index - self.high) < abs(index - self.low) or index > self.high)
        self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons():
            self._set(min(max(self._at(event), 0), len(self.values) - 1))

    def mouseReleaseEvent(self, _event):
        self._report()  # filtering rebuilds the listing, so not on every step of a drag

    def event(self, event):
        # The window moves between files with the arrows; while focused they are the slider's.
        if event.type() == QEvent.ShortcutOverride and event.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Left, Qt.Key_Right):
            index = (self.low, self.high)[self.handle] + (1 if event.key() == Qt.Key_Right else -1)
            if self._set(min(max(index, 0), len(self.values) - 1)):
                self._report()
        elif event.key() in (Qt.Key_Up, Qt.Key_Down):
            self.handle = 1 - self.handle
            self.update()
        else:
            super().keyPressEvent(event)


class Trend(QWidget):
    """A sparkline over its filled area."""

    def __init__(self, points, theme, label, name="sizeTrend", height=44):
        super().__init__(objectName=name)
        self.points, self.colours = list(points), theme
        self.setFixedHeight(height)
        self.setAccessibleName(label)
        self.setToolTip(label)

    def paintEvent(self, _event):
        if len(self.points) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        low, high = min(self.points), max(self.points)
        step, span = self.width() / (len(self.points) - 1), high - low or 1
        line = [QPointF(i * step, self.height() - 3 - (self.height() - 6) * (v - low) / span)
                for i, v in enumerate(self.points)]
        colour = QColor(self.colours["active"])
        fill = QColor(colour)
        fill.setAlpha(45)
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawPolygon(QPolygonF([QPointF(0, self.height()), *line, QPointF(self.width(), self.height())]))
        p.setPen(QPen(colour, 1.5))
        p.drawPolyline(QPolygonF(line))


class Rings(QWidget):
    """Nested rings, outermost first: parts of (label, fraction, colour), with the figures beside."""

    def __init__(self, parts, theme):
        super().__init__(objectName="nestedRings")
        self.parts, self.colours = parts, theme
        self.setFixedHeight(92)
        self.setAccessibleName(" · ".join(f"{name} {part:.0%}" for name, part, _ in parts))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for index, (name, part, colour) in enumerate(self.parts):
            inset = 5 + index * 12
            circle = QRectF(inset, inset, 92 - 2 * inset, 92 - 2 * inset)
            p.setPen(QPen(QColor(self.colours["line"]), 8))
            p.drawEllipse(circle)
            p.setPen(QPen(QColor(colour), 8, Qt.SolidLine, Qt.RoundCap))
            if part > 0:
                p.drawArc(circle, 90 * 16, -max(1, round(360 * 16 * part)))
            p.setPen(QColor(colour))
            p.drawText(QRectF(106, 20 + index * 19, self.width() - 106, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       f"● {name} {part:.0%}")


class LoadingDots(QWidget):
    """Three dots taking turns, beside what is being waited for."""

    def __init__(self, text, theme, moving=True):
        super().__init__(objectName="loadingDots")
        self.text, self.colours, self.turn = text, theme, 0
        self.setFixedHeight(20)
        self.setAccessibleName(text)
        self.timer = QTimer(self, interval=260)
        self.timer.timeout.connect(self._step)
        if moving:
            self.timer.start()

    def _step(self):
        self.turn = (self.turn + 1) % 3
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for i in range(3):
            colour = QColor(self.colours["active"])
            colour.setAlpha(255 if i == self.turn else 70)
            p.setBrush(colour)
            p.drawEllipse(QRectF(i * 13, 6, 8, 8))
        p.setPen(QColor(self.colours["text_faint"]))
        p.drawText(QRectF(46, 0, self.width() - 46, 20), Qt.AlignLeft | Qt.AlignVCenter, self.text)
