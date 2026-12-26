"""The one panel the floating tools share: it pours out of a button and slides to the next."""

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QLayout, QVBoxLayout


class ToolPanel(QFrame):
    NECK, PAD = 8, 8

    def __init__(self, host, theme):
        super().__init__(host, objectName="toolPanel")
        self.colours = theme
        self.anchor = 0  # x of the button it pours from, in the host
        self.content = None
        self.setFocusPolicy(Qt.StrongFocus)
        self.lay = QVBoxLayout(self)
        self.lay.setSizeConstraint(QLayout.SetNoConstraint)  # so it can grow out of a button
        self.lay.setContentsMargins(self.PAD, self.PAD + self.NECK, self.PAD, self.PAD)
        self.radius = int(self.colours["radius_btn"].removesuffix("px"))
        self.anim = QPropertyAnimation(self, b"geometry", self)
        self.anim.setEasingCurve(QEasingCurve.OutBack)
        self.anim.finished.connect(self._arrived)
        self.closing = False
        self.hide()

    def pour(self, content, button, ceiling, duration):
        if self.content is not None and self.content is not content:
            self.lay.removeWidget(self.content)
            self.content.hide()
            self.content.deleteLater()
        self.content = content
        self.lay.addWidget(content)
        content.show()
        host = self.parentWidget()
        spot = button.mapTo(host, QPoint(button.width() // 2, 0))
        hint = content.sizeHint()
        width = hint.width() + 2 * self.PAD
        height = hint.height() + 2 * self.PAD + self.NECK
        x = max(4, min(spot.x() - width // 2, host.width() - width - 4))
        target = QRect(x, ceiling, width, height)  # the neck touches the buttons
        start = self.geometry() if not self.isHidden() else self._drop(spot.x(), target.top())
        self.anchor, self.closing = spot.x(), False
        self.show()
        self.raise_()
        self._move(start, target, duration)

    def drain(self, duration):
        if self.isHidden():
            return
        self.closing = True
        self._move(self.geometry(), self._drop(self.anchor, self.geometry().top()), duration)

    @staticmethod
    def _drop(x, top):
        return QRect(x - 15, top, 30, 19)

    def _move(self, start, target, duration):
        self.anim.stop()
        if not duration:
            self.setGeometry(target)
            self._arrived()
            return
        self.anim.setDuration(duration)
        self.anim.setStartValue(start)
        self.anim.setEndValue(target)
        self.anim.start()

    def _arrived(self):
        if self.closing:
            self.hide()

    def paintEvent(self, _event):
        body = QRectF(0.5, self.NECK + 0.5, self.width() - 1, self.height() - self.NECK - 1)
        path = QPainterPath()
        path.addRoundedRect(body, self.radius, self.radius)
        # The neck that joins it to its button.
        x = max(self.radius + 16, min(self.anchor - self.x(), self.width() - self.radius - 16))
        low, tip = body.top() + 1, 0.5
        neck = QPainterPath()
        neck.moveTo(x - 16, low)
        neck.cubicTo(x - 6, low, x - 9, tip, x, tip)
        neck.cubicTo(x + 9, tip, x + 6, low, x + 16, low)
        neck.closeSubpath()
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setBrush(QColor(self.colours.get("popover", self.colours["surface"])))
            painter.setPen(QPen(QColor(self.colours.get("popover_border", self.colours["line"])), 1))
            painter.drawPath(path.united(neck))
