"""QuickView motion studies. Run python scripts/playground.py [--check]."""

import difflib
import json
import math
import sys
import time
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QProcess,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import (
    QColor,
    QIcon,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QShortcut,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from qv.desktop import theme as ui
from qv.preview.layout import COLOURS, format_icon

if __package__:
    from .playground_components import LIBRARIES, Gallery
    from .playground_surfaces import BREAKDOWNS, SCREENS, VARIANTS, Surface
else:
    from playground_components import LIBRARIES, Gallery
    from playground_surfaces import BREAKDOWNS, SCREENS, VARIANTS, Surface

A = Qt.AlignCenter
SCENES = {
    "Folder overview": (
        "folders",
        "Select a category to inspect its share of the scan.",
    ),
    "Cover flow": (
        "images",
        "Use Previous / Next or click either side of the artwork.",
    ),
    "Media timeline": ("media", "Drag across the waveform or adjust the seek control."),
    "Data explorer": (
        "data",
        "Choose a series and move across the chart to inspect values.",
    ),
    "Activity rings": ("performance", "Inspect independent resource limits."),
    "Image channels": ("renderers", "Toggle channels to isolate their distributions."),
    "Liquid menu": ("actions", "Open the capsule, then choose a sample action."),
    "Image comparison": (
        "layouts",
        "Scrub the divider to compare two colour treatments.",
    ),
    "Quick actions": ("focus", "Switch tools and adjust the active setting."),
    "Search & filters": ("file-managers", "Expand search and combine file categories."),
    "Notification capsule": ("diagnostics", "Trigger an event or dismiss the capsule."),
    "Permission banner": (
        "integrations",
        "Try a one-time decision. No network requests are made.",
    ),
    "Loading states": (
        "engines",
        "Replay a transition from placeholder to loaded preview.",
    ),
    "Code comparison": ("code", "Edit either sample and recompute the line changes."),
    "Profile switcher": (
        "profiles",
        "Explore session presets without changing QuickView.",
    ),
    "Theme & menu": (
        "appearance",
        "Try the theme switch and morphing navigation icon.",
    ),
    "Shortcuts": ("shortcuts", "Press a keycap to try its playground action."),
}
FILES = [
    "Obsidian.flac",
    "Cover.png",
    "Notes.md",
    "Session.wav",
    "Tracks.csv",
    "Booklet.pdf",
]
KINDS = {
    "folders": "folder",
    "images": "image",
    "media": "audio",
    "data": "csv",
    "renderers": "image",
    "layouts": "image",
    "code": "text",
    "file-managers": "folder",
}
FILE_ICONS = ["music", "image", "file-text", "music", "layers", "file-text"]
COLORS = [
    ui.AMBER,
    "#73d7bc",
    "#919aff",
    "#eb8999",
    "#70bcff",
    COLOURS["folder"],
    COLOURS["image"],
]
DEFAULT = {
    "Theme": "Dark",
    "Accent": "Amber",
    "Motion": "Standard",
    "Duration": 320,
    "Spring": 35,
    "Viscosity": 55,
    "Radius": 12,
    "Spacing": 8,
    "Text size": 13,
    "Surface opacity": 100,
}
CHOICES = {
    "Theme": ["Dark", "Light"],
    "Accent": ["Amber", "Mint", "Iris", "Rose", "Sky", "Blue", "Teal"],
    "Motion": ["Off", "Reduced", "Standard", "Expressive"],
}
RANGES = {
    "Duration": (80, 1100),
    "Spring": (0, 100),
    "Viscosity": (0, 100),
    "Radius": (0, 28),
    "Spacing": (6, 20),
    "Text size": (12, 18),
    "Surface opacity": (50, 100),
}


def button(name, fn):
    b = QPushButton(name.title() if " " in name else name)
    b.clicked.connect(lambda checked=False: fn())
    return b


def row(layout):
    r = QHBoxLayout()
    layout.addLayout(r)
    return r


def box(layout):
    w = QFrame()
    w.setObjectName("panel")
    v = QVBoxLayout(w)
    v.setContentsMargins(12, 14, 12, 14)
    layout.addWidget(w)
    return v


class ElasticSlider(QSlider):
    """Keep native keyboard and accessibility semantics, animate the paint only."""

    def __init__(self, lab):
        super().__init__(Qt.Horizontal)
        self.lab = lab
        self.setMinimumHeight(36)
        self.stretch = 0.0
        self.spring = QVariantAnimation(self)
        self.spring.valueChanged.connect(self.set_stretch)
        self.sliderPressed.connect(lambda: self.animate(1.0))
        self.sliderReleased.connect(lambda: self.animate(0.0))

    def set_stretch(self, v):
        self.stretch = v
        self.update()

    def animate(self, target):
        self.spring.stop()
        s = self.lab.settings
        if s["Motion"] in ("Reduced", "Off"):
            self.set_stretch(0.0)
            return
        curve = QEasingCurve(QEasingCurve.OutBack)
        curve.setOvershoot(s["Spring"] / 30)
        self.spring.setEasingCurve(curve)
        self.spring.setDuration(s["Duration"] // 2 if target else s["Duration"])
        self.spring.setStartValue(self.stretch)
        self.spring.setEndValue(target)
        self.spring.start()

    def drag(self, e):
        self.setValue(round(100 * (e.position().x() - 20) / (self.width() - 40)))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.setSliderDown(True)
            self.drag(e)

    def mouseMoveEvent(self, e):
        if self.isSliderDown():
            self.drag(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.setSliderDown(False)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            x = 20 + (self.width() - 40) * self.value() / 100
            y = self.height() / 2
            a = self.lab.accent
            r = 2 + 2 * self.stretch
            d = 7 + self.stretch * self.lab.settings["Viscosity"] * 0.085
            p.setPen(Qt.NoPen)
            for width, col in [(self.width() - 40, self.lab.line), (x - 20, a)]:
                p.setBrush(QColor(col))
                p.drawRoundedRect(QRectF(20, y - r, width, 2 * r), r, r)
            p.setPen(
                QPen(QColor(self.lab.fg if self.hasFocus() else self.lab.panel), 2)
            )
            p.drawRoundedRect(QRectF(x - d, y - 7, 2 * d, 14), 7, 7)


class Canvas(QWidget):
    def __init__(self, lab):
        super().__init__()
        self.lab = lab
        self.setMinimumSize(400, 310)
        self.setMouseTracking(True)
        self.anim = QVariantAnimation(self)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.valueChanged.connect(self.tick)
        self.t = 1.0
        self.hits = []
        self.cursor = None

    def tick(self, t):
        self.t = t
        if self.lab.scene == "Code comparison" and hasattr(self.lab, "fade"):
            self.lab.fade.setOpacity(0.3 + 0.7 * t)
        self.update()

    def replay(self):
        self.anim.stop()
        s = self.lab.settings
        if s["Motion"] == "Off":
            self.tick(1.0)
            return
        self.anim.setDuration(
            min(120, s["Duration"]) if s["Motion"] == "Reduced" else s["Duration"]
        )
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.tick(0.0)
        self.anim.start()

    def mouseMoveEvent(self, e):
        self.cursor = e.position()
        if e.buttons() & Qt.LeftButton and self.lab.scene in (
            "Media timeline",
            "Image comparison",
        ):
            self.seek()
        self.update()

    def leaveEvent(self, e):
        self.cursor = None
        self.update()

    def seek(self):
        if self.lab.scene == "Image comparison":
            self.lab.slider.setValue(round(self.cursor.x() * 100 / self.width()))
            return
        self.lab.slider.setValue(
            round(100 * (self.cursor.x() - 22) / (self.width() - 44))
        )

    def mousePressEvent(self, e):
        self.cursor = e.position()
        if self.lab.scene in ("Media timeline", "Image comparison"):
            self.seek()
        for rect, fn in self.hits:
            if rect.contains(self.cursor):
                fn()
                break

    def paintEvent(self, event):
        start = time.perf_counter()
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            self.p = p
            self.hits = []
            self.draw()
        self.lab.paint_ms = (time.perf_counter() - start) * 1000
        if self.t == 1.0 and self.lab.perf.text() == "":
            self.lab.perf.setText(f"Canvas paint   {self.lab.paint_ms:.2f} ms")

    def rect(self, x, y, w, h, c, r=None):
        p = self.p
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c))
        rc = QRectF(x, y, w, h)
        r = self.lab.settings["Radius"] if r is None else r
        p.drawRoundedRect(rc, r, r)
        return rc

    def label(self, x, y, w, h, msg, size=14, col=None, bold=False, align=A):
        p = self.p
        f = p.font()
        f.setPixelSize(size + self.lab.settings["Text size"] - 14)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(col or self.lab.fg))
        p.drawText(
            QRectF(x, y, w, h),
            align,
            p.fontMetrics().elidedText(str(msg), Qt.ElideRight, int(max(0, w))),
        )

    def arc(self, x, y, r, a, b, col, width):
        self.p.setBrush(Qt.NoBrush)
        self.p.setPen(QPen(QColor(col), width, Qt.SolidLine, Qt.FlatCap))
        self.p.drawArc(
            QRectF(x - r, y - r, 2 * r, 2 * r), int(1440 - a * 16), int(-b * 16)
        )

    def draw(self):
        l = self.lab
        s = l.settings
        name = l.scene
        w = self.width()
        h = self.height()
        x = w / 2
        y = h / 2
        p = self.p
        c = l.accent
        fg = l.fg
        mut = l.muted
        i = l.index
        t = self.t if s["Motion"] != "Reduced" else 1.0
        k = t + math.sin(t * math.pi * 2) * t * (1 - t) * s["Spring"] / 100 * (
            1.8 if s["Motion"] == "Expressive" else 1
        )
        colors = [c] + [v for v in COLORS if v != c]
        if name in ("Folder overview", "Activity rings"):
            folder = name == "Folder overview"
            vals = [42, 28, 18, 12] if folder else [78, 54, 32]
            labels = (
                ["Audio", "Images", "Documents", "Other"]
                if folder
                else ["Cache", "Memory", "Disk"]
            )
            cx = w * 0.30
            r = min(w * 0.205, h * 0.34)
            if folder:
                colors = ["#ff9670", "#7d90f4", "#b591af", "#63c9bb"]
            left = Qt.AlignLeft | Qt.AlignVCenter
            self.label(
                w * 0.61,
                6,
                w * 0.26,
                26,
                "Contents" if folder else "Resources",
                13,
                mut,
                align=left,
            )
            self.label(w - 60, 6, 60, 26, "Share" if folder else "Usage", 13, mut)
            self.rect(w * 0.59, 0, 1, h, l.line, 0)
            self.rect(w * 0.59, 34, w * 0.41, 1, l.line, 0)
            a = 0
            for j, v in enumerate(vals):
                rad = r if folder else r - j * 23
                if not folder:
                    self.arc(cx, y, rad, 0, 360, l.line, 14)
                self.arc(
                    cx,
                    y,
                    rad,
                    a,
                    max(0, v * 3.6 * t - 0.6),
                    colors[j],
                    r * (0.54 if i == j else 0.49) if folder else 14,
                )
                if folder:
                    a += v * 3.6
                yy = 38 + j * 31
                region = self.rect(
                    w * 0.59, yy, w * 0.41, 30, l.line if i == j else l.bg, 0
                )
                self.hits.append((region, lambda j=j: l.choose(j)))
                self.rect(w * 0.61, yy + 11, 8, 8, colors[j], 4)
                self.label(
                    w * 0.61 + 15,
                    yy,
                    w * 0.39 - 72,
                    30,
                    labels[j],
                    13,
                    fg,
                    False,
                    Qt.AlignLeft | Qt.AlignVCenter,
                )
                self.label(w - 57, yy, 55, 30, f"{v}%", 13, fg, True)
            if folder:
                self.label(
                    0, y - 32, cx * 2, 40, f"{24 * vals[i] * t / 100:.1f}", 18, fg, True
                )
                self.label(0, y + 6, cx * 2, 24, "GB of 24 GB", 13, mut)
            else:
                self.label(0, y - 14, cx * 2, 28, f"{vals[i]}%", 14)
        elif name == "Cover flow":
            titles = ["Orbit", "Monolith", "Afterglow", "Low Tide", "Rift"]
            side = min(h * 0.70, w * 0.52)
            for off in [-2, 2, -1, 1, 0]:
                j = (i + off) % 5
                d = off + l.direction * (1 - k)
                z = side * (1 - 0.14 * min(abs(d), 2))
                left = x + d * side * 0.69 - z / 2
                top = y - z / 2 - 15
                p.save()
                p.translate(left, top)
                p.shear(0, 0.11 * max(-1, min(d, 1)))
                path = QPainterPath()
                path.addRoundedRect(QRectF(0, 0, z, z), s["Radius"], s["Radius"])
                p.setClipPath(path)
                grad = QLinearGradient(0, 0, z, z)
                grad.setColorAt(0, QColor(colors[j]))
                grad.setColorAt(1, QColor("#151531"))
                p.fillPath(path, grad)
                for n in range(25):
                    self.arc(
                        z * 0.72,
                        z * 0.68,
                        z * (0.09 + n * 0.029),
                        0,
                        360,
                        "#88172232",
                        2,
                    )
                self.label(
                    8,
                    z * 0.08,
                    z - 16,
                    40,
                    titles[j].upper(),
                    int(z * 0.096),
                    ui.accent_ink(colors[j]),
                    True,
                )
                if off:
                    p.fillPath(path, QColor("#66000000"))
                p.restore()
            self.label(
                0, y + side / 2, w, 36, f"{i + 1} / 5    ·    {titles[i]}", 15, fg, True
            )
            for d in [-1, 1]:
                self.hits.append(
                    (QRectF(0 if d < 0 else x, 0, x, h), lambda d=d: l.step(d))
                )
        elif name in ("Data explorer", "Image channels", "Media timeline"):
            media = name == "Media timeline"
            image = name == "Image channels"
            n = 100 if media or image else 24
            width = w - 44
            step = width / n
            base = y if media else h - 44
            pos = (
                min(n - 1, max(0, int((self.cursor.x() - 22) / step)))
                if self.cursor
                else n - 1
            )
            for j in range(3) if image else [i]:
                if image and not l.buttons[j].isChecked():
                    continue
                data = [
                    round(
                        85 * math.exp(-(((q - 27 - j * 20) / 19) ** 2))
                        + 6 * math.sin(q) ** 2
                    )
                    if image
                    else int(
                        15
                        + 70 * abs(math.sin(q * 0.18 + j) * math.cos(q * 0.72 + 1))
                        + q % 11
                    )
                    for q in range(n)
                ]
                color = ["#ea6979", "#54ca8a", "#668eff"][j] if image else c
                path = QPainterPath()
                path.moveTo(22, base)
                for q, v in enumerate(data):
                    u = 22 + q * step
                    z = v * t * (h - 124) / 100
                    if media:
                        self.rect(
                            u,
                            y - z / 2,
                            step * 0.7,
                            z,
                            c if q < l.slider.value() else l.line,
                            2,
                        )
                    elif l.mode == "Bars" and not image:
                        self.rect(u, base - z, step * 0.74, z, c, 3)
                    else:
                        path.lineTo(u + step / 2, base - z)
                if not media and (image or l.mode != "Bars"):
                    p.setPen(QPen(QColor(color), 2))
                    p.setBrush(Qt.NoBrush)
                    p.drawPath(path)
                    path.lineTo(w - 22, base)
                    p.fillPath(path, QColor("#35" + color[1:]))
            if media:
                sec = round(258 * l.slider.value() / 100)
                self.label(0, 12, w, 40, "Obsidian   /   04:18", 18, fg, True)
                self.label(
                    0,
                    h - 62,
                    w,
                    44,
                    f"{sec // 60:02}:{sec % 60:02}",
                    16,
                    ui.readable(c, l.colours),
                    True,
                )
            elif image:
                self.label(0, 10, w, 40, "Channel Distribution", 15)
            else:
                self.label(
                    16,
                    6,
                    w * 0.6,
                    34,
                    ["Throughput · MB/s", "Latency · ms", "CPU · %"][i],
                    15,
                    mut,
                    True,
                    Qt.AlignLeft | Qt.AlignVCenter,
                )
                self.label(
                    16,
                    38,
                    145,
                    36,
                    round(data[pos] * t),
                    28,
                    fg,
                    True,
                    Qt.AlignLeft | Qt.AlignVCenter,
                )
                for q, v in enumerate(data):
                    self.rect(w - 134 + q * 5, 60 - v * 0.38, 3, v * 0.38, c, 1)
                self.label(0, h - 35, w, 30, f"Sample {pos + 1} of 24", 13, mut)
                self.rect(22 + (pos + 0.5) * step, 86, 1, base - 86, mut, 0)
        else:
            self.feedback(w, h, k, t)

    def feedback(self, w, h, k, t):
        l = self.lab
        x = w / 2
        y = h / 2
        c = l.accent
        name = l.scene
        ink = l.ink
        if name == "Theme & menu":
            u = k if l.expanded else 1 - k
            self.rect(x - 148, y - 38, 76, 76, l.colours["btn"])
            self.p.save()
            self.p.translate(x - 110, y)
            for sign in [-1, 1]:
                self.p.save()
                self.p.translate(0, sign * 12 * (1 - u))
                self.p.rotate(sign * 45 * u)
                self.rect(-18, -2, 36, 4, c, 2)
                self.p.restore()
            self.rect(-18 * (1 - u), -2, 36 * (1 - u), 4, c, 2)
            self.p.restore()
            self.hits.append((QRectF(x - 148, y - 38, 76, 76), l.hamburger))
            self.hits.append(
                (self.rect(x + 2, y - 38, 146, 76, l.line, 38), l.switch_theme)
            )
            a = 1 if l.settings["Theme"] == "Light" else 0
            pos = l.old_theme + (a - l.old_theme) * k
            self.rect(x + 10 + pos * 70, y - 30, 60, 60, c, 30)
            if not a:
                self.rect(x + 29 + pos * 70, y - 31, 44, 44, l.line, 22)
            self.label(
                0,
                y + 60,
                w,
                40,
                "Navigation open" if l.expanded else "Navigation closed",
            )
            return
        if name == "Loading states":
            for j, f in enumerate(FILES[:4]):
                yy = y - 114 + j * 58
                self.rect(14, yy, 44, 44, l.panel, 6)
                if t > (j + 1) * 0.21:
                    ui.icon(FILE_ICONS[j], l.fg).paint(self.p, 25, int(yy + 11), 22, 22)
                    self.label(
                        72,
                        yy,
                        w - 85,
                        44,
                        f,
                        15,
                        l.fg,
                        True,
                        Qt.AlignLeft | Qt.AlignVCenter,
                    )
                else:
                    self.rect(74, yy + 12, w * (0.42 + j * 0.08), 18, l.line)
            return
        if name == "Image comparison":
            cut = w * l.slider.value() / 100
            for start, end, pair in [
                (0, cut, ("#c4ccd9", "#454f69")),
                (cut, w, (c, "#475191")),
            ]:
                self.p.save()
                self.p.setClipRect(QRectF(start, 0, end - start, h))
                g = QLinearGradient(0, 0, 0, h)
                g.setColorAt(0, QColor(pair[0]))
                g.setColorAt(1, QColor(pair[1]))
                self.p.fillRect(self.rect(0, 0, w, h, l.line, 0), g)
                self.arc(x, y, min(w, h) * 0.22, 0, 360, "#bcffffff", 26)
                for j in range(4):
                    path = QPainterPath()
                    path.moveTo(0, h)
                    for q in range(w + 1):
                        path.lineTo(
                            q,
                            h
                            * (
                                0.54
                                + j * 0.11
                                + 0.08 * math.sin(q * 0.015 + j)
                                + 0.035 * math.cos(q * 0.04 + j)
                            ),
                        )
                    path.lineTo(w, h)
                    self.p.fillPath(path, QColor("#60131d34"))
                self.p.restore()
            self.rect(cut - 1, 0, 2, h, "#ffffff", 0)
            self.label(4, h - 50, 100, 40, "Original", 14, "#ffffff")
            self.label(w - 104, h - 50, 100, 40, "Adjusted", 14, "#ffffff")
            return
        if name == "Liquid menu":
            u = k if l.opened else 1 - k
            trigger = self.rect(x - 90, y - 121, 180, 50, c, 25)
            self.hits.append((trigger, l.toggle_menu))
            self.label(
                x - 90,
                y - 121,
                180,
                50,
                "Close" if l.opened else "Actions",
                15,
                ink,
                True,
            )
            ui.icon("x" if l.opened else "menu", ink).paint(
                self.p, int(x - 70), int(y - 105), 18, 18
            )
            if u > 0:
                z = max(0, min(u, 1))
                neck = (1 - z) * l.settings["Viscosity"]
                self.rect(x - neck / 2, y - 74, neck, 32, c, 8)
                self.rect(
                    x - 128 * z, y - 61 + 12 * z, 256 * z, 165 * z, l.colours["surface"]
                )
                if z > 0.85:
                    for j, action in enumerate(
                        ["Open With…", "Pin Preview", "Show Properties"]
                    ):
                        rc = QRectF(x - 118, y - 42 + j * 50, 236, 47)
                        if self.cursor and rc.contains(self.cursor):
                            self.rect(rc.x(), rc.y(), 236, 47, l.colours["btn_hover"])
                        ui.icon(["app-window", "pin", "panel-right"][j], l.fg).paint(
                            self.p, int(rc.x() + 12), int(rc.y() + 15), 16, 16
                        )
                        self.label(
                            rc.x() + 40,
                            rc.y(),
                            190,
                            47,
                            action,
                            14,
                            l.fg,
                            align=Qt.AlignLeft | Qt.AlignVCenter,
                        )
                        self.hits.append(
                            (rc, lambda action=action: l.toggle_menu(action))
                        )
            return
        if name == "Quick actions":
            xx = x + 100 * (l.previous + (l.index - l.previous) * k - 1)
            spread = l.settings["Viscosity"] * 0.25
            self.rect(x - 150, y - 66, 300, 54, l.colours["surface"], 27)
            self.rect(
                xx - 44 - spread * (1 - t), y - 61, 88 + 2 * spread * (1 - t), 44, c, 22
            )
            for j, title in enumerate(["Zoom", "Light", "Volume"]):
                rc = QRectF(x - 150 + j * 100, y - 66, 100, 54)
                self.hits.append((rc, lambda j=j: l.choose(j)))
                self.label(
                    rc.x(),
                    rc.y(),
                    100,
                    54,
                    title,
                    13,
                    ink if abs(rc.center().x() - xx) < 48 else l.fg,
                    True,
                )
            path = QPainterPath()
            path.moveTo(xx - 13 - spread, y - 24)
            path.cubicTo(
                xx - spread * 0.3,
                y,
                xx - spread * 0.3,
                y + 20,
                xx - 18 - spread,
                y + 30,
            )
            path.lineTo(xx + 18 + spread, y + 30)
            path.cubicTo(
                xx + spread * 0.3,
                y + 20,
                xx + spread * 0.3,
                y,
                xx + 13 + spread,
                y - 24,
            )
            path.closeSubpath()
            if spread:
                self.p.fillPath(path, QColor(c))
            self.rect(x - 155, y + 22, 310, 60, l.colours["surface"], 12)
            self.label(x - 149, y + 22, 298, 60, f"{l.slider.value()}%", 20, l.fg, True)
            return
        if name in ("Shortcuts", "Profile switcher", "Permission banner"):
            self.p.setOpacity(t)
            self.p.translate(0, 8 * (1 - k))
        if name == "Shortcuts":
            for j, (action, key) in enumerate(
                [
                    ("Filter Studies", "Ctrl+K"),
                    ("Replay", "Ctrl+R"),
                    ("Change Theme", "Ctrl+T"),
                ]
            ):
                yy = y - 72 + j * 48
                self.label(
                    x - 176, yy, 240, 40, action, align=Qt.AlignLeft | Qt.AlignVCenter
                )
                keycap = self.rect(x + 96, yy + 5, 80, 30, l.colours["btn"], 6)
                self.hits.append((keycap, (l.find.setFocus, l.replay, l.theme)[j]))
                self.label(x + 96, yy + 5, 80, 30, key, 13)
                if j < 2:
                    self.rect(x - 176, yy + 43, 352, 1, l.line, 0)
            return
        if name == "Profile switcher":
            icon = ["general", "code", "images", "media", "documents", "layouts"][
                l.index
            ]
            QIcon(str(ui.ARTWORK / "peek" / (icon + ".png"))).paint(
                self.p, int(x - 32), int(y - 82), 64, 64
            )
            self.label(0, y - 12, w, 32, l.buttons[l.index].text(), 17, l.fg, True)
            self.label(0, y + 22, w, 26, l.message, 14, l.muted)
            return
        if not l.message:
            return
        if name == "Permission banner":
            self.rect(0, 0, w, 42, l.panel, 0)
            self.rect(0, 41, w, 1, l.line, 0)
            ui.icon("circle-alert", l.fg).paint(self.p, 12, 12, 18, 18)
            self.label(
                42,
                0,
                w - 52,
                42,
                l.message,
                14,
                l.fg,
                align=Qt.AlignLeft | Qt.AlignVCenter,
            )
            ui.icon("image", l.muted).paint(self.p, int(x - 32), int(y - 32), 64, 64)
            self.label(0, y + 38, w, 32, "Cover.png", 14, l.fg, True)
            return
        width = 44 + (min(w - 22, 420) - 44) * k
        self.rect(
            x - width / 2, y - 22, width, 44, l.panel, min(8, l.settings["Radius"])
        )
        if t > 0.53:
            icon = "circle-check"
            if l.message == "Preview unavailable":
                icon = "circle-alert"
            ui.icon(icon, ui.readable(c, l.colours)).paint(
                self.p, int(x - width / 2 + 12), int(y - 9), 18, 18
            )
            self.label(
                x - width / 2 + 42,
                y - 22,
                width - 54,
                44,
                l.message,
                14,
                l.fg,
                align=Qt.AlignLeft | Qt.AlignVCenter,
            )
        else:
            for j in range(3):
                self.rect(x - 14 + j * 12, y - 3 + 4 * math.sin(t * 15 + j), 6, 6, c, 3)


RELATED = {
    "Ant Design": ("Archive Preview", "Extraction"),
    "Blueprint": ("Data Preview", "Heatmap"),
    "BoardUI": ("Folder Preview", "Contents"),
    "daisyUI": ("Image Preview", "Before & After"),
    "Fluent UI": ("Document Preview", "Outline"),
    "Headless UI": ("Document Preview", "Reading Tools"),
    "HeroUI": ("Image Preview", "Palette"),
    "Layui": ("Folder Preview", "Filters"),
    "Magic UI": ("Loading States", "File List"),
    "Mantine": ("Media Preview", "Spectrogram"),
    "MudBlazor": ("Media Preview", "Cue Points"),
    "PyHuskarUI": ("Image Preview", "Magnifier"),
    "Radix Primitives": ("Image Preview", "Zoom"),
    "Radix Themes": ("Settings", "Profiles"),
    "React Bits": ("Loading States", "Progressive Image"),
    "Recharts": ("Data Preview", "Area"),
    "shadcn/ui": ("Settings", "Shortcuts"),
    "Tremor": ("Data Preview", "Box Plot"),
    "Vant": ("Archive Preview", "Compression"),
    "Vercel UI": ("Folder Preview", "Filmstrip"),
}


class Lab(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("QuickView Component Playground")
        self.setWindowIcon(QIcon(str(ui.APP_ICON)))
        self.resize(1410, 840)
        self.surface = None
        self.settings = DEFAULT.copy()
        self.fields = {}
        self.paint_ms = 0
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        left = box(layout)
        left.parentWidget().setObjectName("navigation")
        brand = row(left)
        logo = QLabel()
        logo.setPixmap(self.windowIcon().pixmap(28, 28))
        brand.addWidget(logo)
        brand.addWidget(QLabel("QuickView"), 1)
        self.find = QLineEdit()
        self.find.setClearButtonEnabled(True)
        self.search_icon = self.find.addAction(QIcon(), QLineEdit.LeadingPosition)
        left.addWidget(self.find)
        self.nav = QListWidget(objectName="studies")
        self.nav.setIconSize(QSize(22, 22))
        self.library = QComboBox()
        self.library.addItems(
            ["QuickView Screens", "Motion Studies", "Component Library"]
        )
        self.library.setAccessibleName("Library")
        left.insertWidget(1, self.library)
        for name, (icon, *_) in (SCREENS | SCENES | LIBRARIES).items():
            self.nav.addItem(name if name in LIBRARIES else name.title())
            item = self.nav.item(self.nav.count() - 1)
            item.setIcon(QIcon(str(ui.ARTWORK / "peek" / (icon + ".png"))))
            item.setData(Qt.UserRole, name)
        self.empty = QLabel("No Matches", objectName="muted")
        left.addWidget(self.empty)
        left.addWidget(self.nav, 1)
        self.study_header = QLabel(objectName="section")
        self.study = QListWidget(objectName="tools")
        self.study.setAccessibleName("Tools")
        left.addWidget(self.study_header)
        left.addWidget(self.study)
        self.find.textChanged.connect(self.filter)
        self.origin = None
        self.related = QPushButton(objectName="relatedScreen")
        self.related.clicked.connect(self.open_related)
        left.addWidget(self.related)
        left.addWidget(button("Live Preview", self.launch_live))
        left.addWidget(QLabel("Sample data only"))
        center = QVBoxLayout()
        layout.addLayout(center, 1)
        center.setContentsMargins(0, 0, 0, 0)
        center.setSpacing(0)
        top = row(center)
        top.setContentsMargins(20, 12, 14, 10)
        top.setSpacing(6)
        self.title = QLabel()
        self.title.setObjectName("heading")
        top.addWidget(self.title, 1)
        top.addWidget(button("PNG", self.capture))
        top.addWidget(button("Replay", self.replay))
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setObjectName("muted")
        meta = row(center)
        meta.setContentsMargins(18, 0, 14, 10)
        meta.setSpacing(12)
        self.badge = QLabel(objectName="badge")
        meta.addWidget(self.badge)
        self.counter = QLabel(objectName="counter")
        meta.addWidget(self.counter)
        meta.addWidget(self.hint, 1)
        self.variant = QComboBox()
        self.variant.setAccessibleName("Variant")
        self.current = QPushButton("Current", checkable=True, autoExclusive=True)
        self.proposed = QPushButton(
            "Proposed", checkable=True, autoExclusive=True, checked=True
        )
        switch = QFrame(objectName="segments")
        group = QHBoxLayout(switch)
        group.setContentsMargins(3, 3, 3, 3)
        group.setSpacing(0)
        group.addWidget(self.current)
        group.addWidget(self.proposed)
        self.switch = switch
        for w in (self.variant, switch):
            meta.addWidget(w)
        meta.addStretch()
        self.study.currentRowChanged.connect(self.change_study)
        self.variant.currentIndexChanged.connect(self.preview)
        self.proposed.toggled.connect(self.preview)
        self.stage = box(center)
        self.stage.parentWidget().setObjectName("stage")
        center.setStretchFactor(self.stage.parentWidget(), 1)
        self.canvas = Canvas(self)
        self.stage.addWidget(self.canvas, 1)
        self.dynamic = QWidget()
        self.stage.addWidget(self.dynamic)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.pin = QLabel()
        self.pin.setAlignment(A)
        self.pin.setWindowTitle("Pinned reference")
        top.insertWidget(1, button("Pin reference", self.reference))
        self.perf = QLabel()

        footer = QFrame(objectName="footer")
        bar = QHBoxLayout(footer)
        bar.setContentsMargins(14, 7, 14, 7)
        bar.addWidget(self.status, 1)
        self.perf.setObjectName("muted")
        bar.addWidget(self.perf)
        center.addWidget(footer)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(268)
        layout.addWidget(scroll)
        tools = QPushButton("Style", checkable=True)
        tools.toggled.connect(scroll.setVisible)
        top.addWidget(tools)
        scroll.hide()
        right = QFrame()
        right.setObjectName("panel")
        scroll.setWidget(right)
        self.inspector = QVBoxLayout(right)
        self.inspector.setContentsMargins(14, 16, 14, 16)
        self.inspector.setSpacing(8)
        self.inspector.addWidget(QLabel("Appearance", objectName="section"))
        for key in (
            "Theme",
            "Accent",
            "Radius",
            "Spacing",
            "Text size",
            "Surface opacity",
            "Motion",
            "Duration",
            "Spring",
            "Viscosity",
        ):
            value = DEFAULT[key]
            if key == "Motion":
                self.inspector.addSpacing(10)
                self.inspector.addWidget(QLabel("Animation", objectName="section"))
            if key in CHOICES:
                field = QComboBox()
                field.addItems(CHOICES[key])
                field.setCurrentText(value)
                field.currentTextChanged.connect(lambda v, key=key: self.adjust(key, v))
                r = row(self.inspector)
                r.addWidget(QLabel(key))
                r.addWidget(field, 1)
            else:
                field = QSlider(Qt.Horizontal)
                field.setRange(*RANGES[key])
                field.setValue(value)
                r = row(self.inspector)
                r.addWidget(QLabel(key.title()), 1)
                label = QLabel(str(value), objectName="muted")
                r.addWidget(label)
                self.inspector.addWidget(field)
                field.valueChanged.connect(
                    lambda v, key=key, label=label: (
                        label.setText(str(v)),
                        self.adjust(key, v),
                    )
                )
            field.setAccessibleName(key)
            self.fields[key] = field
        self.inspector.addWidget(QLabel("Presets", objectName="section"))
        r = row(self.inspector)
        r.addWidget(button("Load", self.load))
        r.addWidget(button("Save", self.save))
        self.inspector.addWidget(button("Reset style", lambda: self.apply(DEFAULT)))
        self.inspector.addStretch()
        self.nav.currentItemChanged.connect(
            lambda item: self.build(item.data(Qt.UserRole)) if item else None
        )
        self.style_lab()
        self.library.currentIndexChanged.connect(self.library_changed)
        self.library_changed()
        for key, fn in [
            ("Ctrl+R", self.replay),
            ("Ctrl+K", self.find.setFocus),
            ("Ctrl+T", self.theme),
        ]:
            QShortcut(QKeySequence(key), self, activated=fn)

    def open_related(self):
        if self.scene in LIBRARIES:
            name, study = RELATED[self.scene]
            self.origin = self.scene
            self.library.setCurrentIndex(0)
        else:
            name, study = self.origin, None
            self.origin = None
            self.library.setCurrentIndex(2)
        self.nav.setCurrentItem(self.nav.findItems(name, Qt.MatchExactly)[0])
        if study:
            self.study.setCurrentItem(self.study.findItems(study, Qt.MatchExactly)[0])

    def launch_live(self):
        sample = {
            "Recharts": "Readings.csv",
            "Tremor": "Inventory.csv",
            "Blueprint": "Inventory.csv",
            "Data Preview": "Inventory.csv",
            "BoardUI": "Survey.json",
            "PyHuskarUI": "Twilight.png",
            "Radix Primitives": "Twilight.png",
            "MudBlazor": SCREENS["Media Preview"][2],
            "Mantine": SCREENS["Media Preview"][2],
            "Vant": "Fieldwork.zip",
            "Image Preview": "Twilight.png",
            "Archive Preview": "Fieldwork.zip",
            "Media Preview": SCREENS["Media Preview"][2],
            "Document Preview": "Notes.md",
            "Code Preview": "Welcome.py",
        }.get(self.scene, "Fieldwork")
        args = [str(Path(__file__).with_name("playground_live.py")), "--sample", sample]
        if self.scene == "Media Preview" and self.surface.current_mode != "Play":
            args.extend(["--view", self.surface.current_mode])
        if self.scene == "BoardUI":
            args.extend(["--chart", "Stage Bars"])
        elif self.scene == "Data Preview" and self.proposed.isChecked():
            args.extend(["--chart", self.surface.study])
        elif (
            self.scene == "Folder Preview" and self.variant.currentText() in BREAKDOWNS
        ):
            args.extend(["--chart", self.variant.currentText()])
        started, _ = QProcess.startDetached(sys.executable, args)
        if not started:
            QMessageBox.warning(
                self, "Live Preview", "Could not launch the QuickView preview process."
            )

    def library_changed(self):
        self.find.setPlaceholderText(
            "Filter Components"
            if self.library.currentIndex() == 2
            else "Filter Studies"
        )
        self.find.clear()
        self.filter("")

    def filter(self, q):
        collection = (SCREENS, SCENES, LIBRARIES)[self.library.currentIndex()]
        first = None
        query = q.casefold().strip()
        for j in range(self.nav.count()):
            item = self.nav.item(j)
            key = item.data(Qt.UserRole)
            text = item.text()
            if key in collection and collection is not SCENES:
                text += " " + " ".join(collection[key][-1])
            match = query in text.casefold()
            if collection is LIBRARIES:
                match = match or query.replace(" ", "") in key.casefold().replace(
                    " ", ""
                )
            hidden = key not in collection or not match
            item.setHidden(hidden)
            if first is None and not hidden:
                first = item
        self.empty.setVisible(first is None)
        if first and (not self.nav.currentItem() or self.nav.currentItem().isHidden()):
            self.nav.setCurrentItem(first)
        if first and query and collection is not SCENES:
            for i in range(self.study.count()):
                if query in self.study.item(i).text().casefold():
                    self.study.setCurrentRow(i)
                    break

    def change_study(self):
        if self.scene in LIBRARIES:
            self.dynamic.reveal(self.study.currentRow())
            return
        if self.scene == "Media Preview" and self.surface:
            self.surface.study = self.study.currentItem().text()
            self.surface.activate_mode(
                "Play" if self.surface.study == "Cue Points" else self.surface.study
            )
            self.status.setText(self.surface.hint())
            return
        if self.scene == "Data Preview" and self.surface:
            self.surface.study = self.study.currentItem().text()
            if self.surface.proposed:
                self.surface.chart.kind.setCurrentText(self.surface.study)
            return
        variants = VARIANTS.get(self.study.currentItem().text(), ())
        self.variant.blockSignals(True)
        self.variant.clear()
        self.variant.addItems(variants)
        self.variant.blockSignals(False)
        self.preview()

    def preview(self):
        if self.scene not in SCREENS:
            return
        self.variant.setVisible(self.variant.count() > 0 and self.proposed.isChecked())
        self.dynamic.hide()
        self.stage.removeWidget(self.dynamic)
        self.dynamic.deleteLater()
        self.surface = Surface(
            self,
            self.scene,
            self.study.currentItem().text(),
            self.variant.currentText(),
            self.proposed.isChecked(),
            ElasticSlider,
        )
        self.dynamic = self.surface
        self.stage.addWidget(self.surface, 1)
        self.status.setText(
            self.surface.hint()
            if self.proposed.isChecked()
            else "Current layout · simulated with sample data"
        )
        self.perf.clear()

    def theme(self):
        self.fields["Theme"].setCurrentIndex(1 - self.fields["Theme"].currentIndex())

    def adjust(self, key, v):
        self.settings[key] = v
        if self.scene in LIBRARIES:
            self.style_lab()
            self.build(self.scene)
        elif self.scene in SCREENS:
            self.style_lab()
            self.preview()
        elif key in ["Duration", "Spring", "Motion", "Viscosity"]:
            self.replay()
        else:
            self.style_lab()

    def style_lab(self):
        s = self.settings
        accent = COLORS[CHOICES["Accent"].index(s["Accent"])]
        # Keep Light reproducible even on desktops with a dark system palette.
        palette = QPalette(Qt.lightGray)
        palette.setColor(QPalette.Window, QColor("#eff0f1"))
        palette.setColor(QPalette.Button, QColor("#ffffff"))
        palette.setColor(QPalette.AlternateBase, QColor("#fcfcfc"))
        palette.setColor(QPalette.Highlight, QColor("#3daee9"))
        c = ui.load(
            "quicklook" if s["Theme"] == "Dark" else "breeze",
            palette,
            "system" if accent == ui.AMBER else accent,
        )
        self.colours = c
        self.accent, self.ink = c["active"], c["on_active"]
        self.bg, self.panel, self.line = c["bg"], c["bg_alt"], c["line"]
        self.fg, self.muted = c["text"], c["text_muted"]
        self.search_icon.setIcon(ui.icon("search", self.muted))
        if self.nav.currentItem() and self.scene in SCENES:
            self.update_icons()
        self.stage.setSpacing(s["Spacing"])
        r = s["Radius"]
        radius = min(r, int(c["radius_btn"][:-2]))
        panel = QColor(self.panel)
        panel.setAlphaF(s["Surface opacity"] / 100)
        focus = ui.readable(self.accent, c)
        self.setStyleSheet(
            ui.SCROLLBARS.substitute(c)
            + f"""
  QWidget {{color:{self.fg};font-size:{s["Text size"]}px;}}
  Lab,QScrollArea,QScrollArea > QWidget {{background:{self.bg};border:none}}
  QFrame#navigation,QFrame#panel {{background:{panel.name(QColor.HexArgb)};border-right:1px solid {self.line}}}
  QFrame#panel {{border:none;border-left:1px solid {self.line}}}
  QFrame#stage,QFrame#footer {{background:{self.bg};border-top:1px solid {self.line}}}
  QFrame#footer {{background:{self.panel}}}
  QFrame#segments {{background:{c["surface"]};border:1px solid {self.line};border-radius:{min(15, r + 3)}px}}
  QFrame#segments QPushButton {{background:transparent;color:{c["text_faint"]};padding:2px 11px;border-radius:{min(11, r)}px}}
  QFrame#segments QPushButton:hover {{background:{c["btn"]}}}
  QFrame#segments QPushButton:checked {{background:{c["btn_hover"]};color:{ui.accent_ink(c["btn_hover"], self.fg)}}}
  QFrame#segments QPushButton:focus {{border-color:{focus}}}
  QLabel,QListWidget,QSlider,QWidget#dynamic {{background:transparent;border:none}}
  QLabel#heading {{font-size:{s["Text size"] + 6}px;font-weight:500}}
  QLabel#badge {{background:{c["surface"]};border:1px solid {self.line};padding:5px;border-radius:{radius}px}}
  QLabel#counter {{border-right:1px solid {self.line};padding-right:12px}}
  QListWidget#studies::item:selected {{background:{self.accent};color:{self.ink}}}
  QComboBox::drop-down {{border:none;width:24px}}
  QComboBox::down-arrow {{image:url("{ui.ICONS / "chevron-down.svg"}");width:14px;height:14px}}
  QLabel#section {{font-weight:600;padding-bottom:7px;border-bottom:1px solid {self.line}}}
  QLabel#muted {{color:{self.muted};font-size:{s["Text size"] - 1}px}}
  QLineEdit,QPlainTextEdit,QPushButton,QComboBox {{background:{c["btn"]};border:1px solid transparent;border-radius:{radius}px;padding:4px 8px}}
  QLineEdit,QPlainTextEdit,QComboBox QAbstractItemView {{background:{self.bg};border:1px solid {c["input_border"]};selection-background-color:{c["sel_tree"]};selection-color:{c["accent_text"]}}}
  QPlainTextEdit {{font-family:monospace}}
  QPushButton:hover,QComboBox:hover {{background:{c["btn_hover"]}}}
  QListWidget::item {{padding:{s["Spacing"] // 2}px 6px;border-radius:{radius}px}}
  QListWidget::item:hover {{background:{c["tree_hover"]}}}
  QListWidget::item:selected {{background:{c["sel_tree"]};color:{c["accent_text"]}}}
  QPushButton:checked {{background:{self.accent};color:{self.ink}}}
  QPushButton:focus,QLineEdit:focus,QPlainTextEdit:focus,QComboBox:focus {{border-color:{focus}}}
  QSlider::groove:horizontal {{height:4px;background:{c["slider_groove"]};border-radius:2px}}
  QSlider::sub-page:horizontal {{background:{self.accent};border-radius:2px}}
  QSlider::handle:horizontal {{background:{self.accent};width:14px;margin:-5px 0;border-radius:7px}}
  QSlider::handle:horizontal:focus {{border:1px solid {focus}}}
  """
        )
        self.nav.parentWidget().setFixedWidth(
            max(222, self.nav.sizeHintForColumn(0) + 42)
        )
        for b in self.findChildren(QPushButton):
            if not self.dynamic.isAncestorOf(b) or not self.surface:
                self.decorate(b)
        self.canvas.update()

    def update_icons(self):
        kind = KINDS.get(SCENES[self.scene][0], "file")
        self.badge.setPixmap(
            format_icon(
                kind, dict(self.colours, accent=COLOURS.get(kind, self.accent))
            ).pixmap(18, 18)
        )
        for results in self.dynamic.findChildren(QListWidget):
            for j in range(results.count()):
                item = results.item(j)
                item.setIcon(
                    ui.icon(
                        FILE_ICONS[FILES.index(item.text())],
                        self.fg,
                        self.colours["accent_text"],
                    )
                )

    def decorate(self, b):
        icon = {
            "Pin Reference": "pin",
            "PNG": "image",
            "Replay": "refresh-cw",
            "Reset Style": "rotate-ccw",
            "Previous": "step-back",
            "Next": "step-forward",
            "Toggle Menu": "menu",
            "Pin": "pin",
            "Properties": "panel-right",
            "Toggle Search": "search",
            "Copy Name": "copy",
            "Dismiss": "x",
            "Compare": "code-xml",
            "Menu": "menu",
            "Change Theme": "palette",
        }.get(b.text())
        if icon:
            b.setIcon(ui.icon(icon, self.fg))

    def apply(self, d):
        if not isinstance(d, dict) or d.keys() != DEFAULT.keys():
            raise ValueError("Unexpected preset keys")
        for k, v in d.items():
            if k in CHOICES:
                if v not in CHOICES[k]:
                    raise ValueError(k)
            elif type(v) != int or not RANGES[k][0] <= v <= RANGES[k][1]:
                raise ValueError(k)
        for k, v in d.items():
            f = self.fields[k]
            f.setCurrentText(v) if k in CHOICES else f.setValue(v)

    def save(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save style", "quickview-style.json", "JSON (*.json)"
        )
        if path:
            try:
                Path(path).write_text(
                    json.dumps(self.settings, indent=2), encoding="utf8"
                )
            except OSError as e:
                QMessageBox.warning(self, "Save failed", str(e))

    def load(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load style", "", "JSON (*.json)")
        if path:
            try:
                self.apply(json.loads(Path(path).read_text(encoding="utf8")))
            except (OSError, ValueError) as e:
                QMessageBox.warning(self, "Invalid style", str(e))

    def replay(self):
        if self.scene in LIBRARIES:
            self.build(self.scene)
            return
        if self.surface:
            self.surface.replay()
            return
        self.perf.clear()
        self.canvas.replay()
        if self.scene == "Code comparison" and self.settings["Motion"] == "Off":
            self.fade.setOpacity(1.0)
        if self.scene == "Code comparison":
            self.compare()

    def choose(self, j):
        self.previous = self.index
        self.index = j
        for n, b in enumerate(self.buttons):
            b.setChecked(n == j)
        if self.scene == "Profile switcher":
            self.message = [
                "Balanced controls",
                "Folder tree and code minimap",
                "Large thumbnails",
                "Artwork and subtitles",
                "Sepia reading",
                "Compact controls",
            ][j]
        self.replay()

    def step(self, d):
        self.direction = d
        self.index = (self.index + d) % 5
        self.replay()

    def notify(self, msg):
        self.message = msg
        self.replay()

    def hamburger(self):
        self.expanded = not self.expanded
        self.old_theme = int(self.settings["Theme"] == "Light")
        self.replay()

    def switch_theme(self):
        self.old_theme = int(self.settings["Theme"] == "Light")
        self.theme()
        self.replay()

    def toggle_menu(self, action=None):
        self.opened = False if action else not self.opened
        self.status.setText(
            "Simulated action  ·  " + action if action else "Sample menu"
        )
        self.replay()

    def reference(self):
        self.pin.setPixmap(self.stage.parentWidget().grab())
        self.pin.setWindowTitle("Reference  /  " + self.scene)
        self.pin.adjustSize()
        self.pin.show()
        self.pin.raise_()

    def closeEvent(self, event):
        self.pin.close()
        super().closeEvent(event)

    def capture(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Capture study", self.scene.replace("/", "-") + ".png", "PNG (*.png)"
        )
        if path and not self.stage.parentWidget().grab().save(path, "PNG"):
            QMessageBox.warning(self, "Capture", "Could not save the image.")

    def copy(self):
        QApplication.clipboard().setText(FILES[0])
        self.notify("Filename copied")

    def compare(self):
        lines = list(
            difflib.ndiff(
                self.before.toPlainText().splitlines(),
                self.after.toPlainText().splitlines(),
            )
        )
        self.diff.setPlainText("\n".join(v for v in lines if not v.startswith("?")))

        highlights = []
        block = self.diff.document().firstBlock()
        while block.isValid():
            mark = block.text()[:1]
            if mark in ("+", "-"):
                selection = QTextEdit.ExtraSelection()
                selection.cursor = QTextCursor(block)
                selection.format.setProperty(QTextFormat.FullWidthSelection, True)
                selection.format.setBackground(
                    QColor("#4047c598" if mark == "+" else "#40ed6471")
                )
                highlights.append(selection)
            block = block.next()
        self.diff.setExtraSelections(highlights)

    def build(self, name):
        if not name:
            return
        self.perf.clear()
        self.canvas.anim.stop()
        self.scene = name
        if name in LIBRARIES:
            self.origin = None
            self.related.setText("Open " + RELATED[name][0])
            self.related.setToolTip(RELATED[name][1])
        elif self.origin:
            self.related.setText("Back to " + self.origin)
            self.related.setToolTip("Return to the component library")
        self.related.setVisible(name in LIBRARIES or bool(self.origin))
        screen = name in SCREENS
        self.title.setText(name.title() if name in SCENES else name)
        self.badge.setVisible(name in SCENES)
        for widget in (self.counter, self.hint):
            widget.setVisible(not screen)
        self.switch.setVisible(screen)
        self.study_header.setVisible(name not in SCENES)
        self.study.setVisible(name not in SCENES)
        if name not in SCENES:
            self.study_header.setText("Preview Tools" if screen else "Components")
            self.study.blockSignals(True)
            self.study.clear()
            self.study.addItems((SCREENS if screen else LIBRARIES)[name][-1])
            height = self.study.sizeHintForRow(0) * self.study.count() + 4
            self.study.setMaximumHeight(height)
            self.study.blockSignals(False)
        self.variant.hide()
        self.buttons = []
        self.surface = None
        if screen:
            self.canvas.hide()
            self.study.setCurrentRow(0)
            return
        self.stage.removeWidget(self.dynamic)
        self.dynamic.hide()
        self.dynamic.deleteLater()
        if name in LIBRARIES:
            self.canvas.hide()
            _, _, hint, titles = LIBRARIES[name]
            self.counter.setText(f"{len(titles)} Components")
            self.hint.setText(hint)
            self.status.setText(
                "Ctrl+K   Filter      Ctrl+R   Reset Examples      Ctrl+T   Theme"
            )
            self.dynamic = Gallery(self, name)
            self.stage.addWidget(self.dynamic, 1)
            return
        self.counter.setText(
            f"Study  {self.nav.currentRow() + 1 - len(SCREENS)} / {len(SCENES)}"
        )
        self.hint.setText(SCENES[name][1])
        self.status.setText("Ctrl+K   Filter      Ctrl+R   Replay      Ctrl+T   Theme")
        self.dynamic = QWidget()
        self.dynamic.setObjectName("dynamic")
        self.update_icons()
        self.stage.addWidget(self.dynamic)
        v = QVBoxLayout(self.dynamic)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.index = self.previous = self.direction = 0
        self.buttons = []
        self.mode = "Area"
        self.message = "Preview ready"
        self.canvas.setVisible(name not in ("Code comparison", "Search & filters"))

        def controls(segmented=False):
            r = row(v)
            r.setAlignment(A)
            r.setSpacing(6)
            if segmented:
                group = QFrame(objectName="segments")
                r.addWidget(group)
                r = QHBoxLayout(group)
                r.setContentsMargins(3, 3, 3, 3)
                r.setSpacing(0)
            return r

        def actions(items):
            r = controls()
            for title, fn in items:
                b = button(title, fn)
                self.decorate(b)
                r.addWidget(b)

        def select(names):
            r = controls(True)
            for j, title in enumerate(names):
                if j == 3 and len(names) > 4:
                    r = controls(True)
                b = button(title, lambda j=j: self.choose(j))
                b.setCheckable(True)
                b.setChecked(j == 0)
                r.addWidget(b)
                self.buttons.append(b)

        if name == "Folder overview":
            select(["Audio", "Images", "Documents", "Other"])
        elif name == "Activity rings":
            select(["Cache", "Memory", "Disk"])
        elif name == "Cover flow":
            actions(
                [("Previous", lambda: self.step(-1)), ("Next", lambda: self.step(1))]
            )
        elif name == "Liquid menu":
            self.opened = True
            actions(
                [
                    ("Toggle menu", self.toggle_menu),
                    ("Pin", lambda: self.toggle_menu("Pin preview")),
                    ("Properties", lambda: self.toggle_menu("Show properties")),
                ]
            )
        elif name in ("Media timeline", "Quick actions", "Image comparison"):
            self.slider = ElasticSlider(self)
            self.slider.setAccessibleName(name)
            self.slider.setRange(0, 100)
            self.slider.setValue(43)
            self.slider.valueChanged.connect(self.canvas.update)
            v.addWidget(self.slider)
            if name == "Quick actions":
                select(["Zoom", "Light", "Volume"])
        elif name == "Data explorer":
            select(["Throughput", "Latency", "CPU"])

            def switch():
                self.mode = "Area" if self.mode == "Bars" else "Bars"
                self.replay()

            actions([("Switch area / bars", switch)])
        elif name in ("Image channels", "Search & filters"):
            search = name == "Search & filters"
            query = QLineEdit()
            query.setPlaceholderText("Search files…")
            results = QListWidget()

            def refresh():
                if search:
                    results.clear()
                    results.addItems(
                        [
                            f
                            for f, j in zip(FILES, [0, 1, 2, 0, 2, 2])
                            if self.buttons[j].isChecked()
                            and query.text().casefold() in f.casefold()
                        ]
                    )
                    self.update_icons()
                self.canvas.update()

            if search:
                animation = QVariantAnimation(query)
                animation.valueChanged.connect(query.setMaximumHeight)

                def toggle_search():
                    animation.stop()
                    target = (
                        0 if query.maximumHeight() > 0 else query.sizeHint().height()
                    )
                    if self.settings["Motion"] in ("Reduced", "Off"):
                        query.setMaximumHeight(target)
                    else:
                        animation.setStartValue(query.height())
                        animation.setEndValue(target)
                        animation.setDuration(self.settings["Duration"])
                        animation.start()
                    if target:
                        query.setFocus()

                actions([("Toggle search", toggle_search)])
                v.addWidget(query)
                query.textChanged.connect(refresh)
            r = controls(True)
            for title in (
                ["Audio", "Images", "Documents"] if search else ["Red", "Green", "Blue"]
            ):
                b = button(title, refresh)
                b.setCheckable(True)
                b.setChecked(True)
                r.addWidget(b)
                self.buttons.append(b)
            if search:
                v.addWidget(results)
                refresh()
            else:
                query.deleteLater()
                results.deleteLater()
        elif name == "Notification capsule":
            actions(
                [
                    ("Copy name", self.copy),
                    ("Error", lambda: self.notify("Preview unavailable")),
                    ("Dismiss", lambda: self.notify("")),
                ]
            )
        elif name == "Permission banner":
            self.message = "Load remote images?"
            actions(
                [
                    ("Keep blocked", lambda: self.notify("Images blocked")),
                    ("Allow once", lambda: self.notify("Allowed for this example")),
                ]
            )
        elif name == "Profile switcher":
            select(
                ["Default", "Developer", "Photographer", "Media", "Reader", "Minimal"]
            )
            self.choose(0)
        elif name == "Theme & menu":
            self.old_theme = int(self.settings["Theme"] == "Light")
            self.expanded = True
            actions([("Menu", self.hamburger), ("Change theme", self.switch_theme)])
        elif name == "Shortcuts":
            actions(
                [
                    ("Ctrl+K", self.find.setFocus),
                    ("Ctrl+R", self.replay),
                    ("Ctrl+T", self.theme),
                ]
            )
        elif name == "Code comparison":
            r = row(v)
            self.before = QPlainTextEdit("def preview(path):\n    return read(path)")
            self.after = QPlainTextEdit(
                "def preview(path):\n    image = decode(path)\n    return image"
            )
            for title, editor in [("Before", self.before), ("After", self.after)]:
                editor.setAccessibleName(title)
                column = QVBoxLayout()
                r.addLayout(column)
                column.addWidget(QLabel(title, objectName="muted"))
                column.addWidget(editor)
            self.diff = QPlainTextEdit()
            self.diff.setReadOnly(True)
            self.fade = QGraphicsOpacityEffect(self.diff)
            self.diff.setGraphicsEffect(self.fade)
            for editor in (self.before, self.after):
                editor.setMaximumBlockCount(400)
            v.addWidget(self.diff)
            actions([("Compare", self.replay)])
        self.replay()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    lab = Lab()
    lab.show()
    if "--check" in sys.argv:
        for theme in CHOICES["Theme"]:
            lab.apply(dict(DEFAULT, Theme=theme, Motion="Off"))
            lab.library.setCurrentIndex(0)
            for j, (name, (_, _, _, studies)) in enumerate(SCREENS.items()):
                lab.nav.setCurrentRow(j)
                for index, study in enumerate(studies):
                    lab.study.setCurrentRow(index)
                    for mode in (lab.current, lab.proposed):
                        mode.click()
                        for variant in (
                            VARIANTS.get(study, ("",))
                            if mode is lab.proposed
                            else ("",)
                        ):
                            lab.variant.setCurrentText(variant)
                            app.processEvents()
                            app.sendPostedEvents(None, QEvent.DeferredDelete)
                            assert (
                                lab.surface.study == study
                                and lab.surface.proposed == (mode is lab.proposed)
                            )
                            panel = lab.surface.inspector
                            assert panel.width() == 270
                            assert panel.horizontalScrollBar().maximum() == 0, (
                                theme,
                                name,
                                study,
                                panel.widget().width(),
                            )
                            if lab.surface.proposed:
                                if study == "Extraction":
                                    lab.surface.extract.click()
                                    assert lab.surface.chart.rows[1][1] == 100
                                elif study == "Filters":
                                    lab.surface.filters["Audio"].click()
                                    assert lab.surface.listing.topLevelItemCount() == 2
                                    lab.surface.query.setText("Session")
                                    assert lab.surface.listing.topLevelItemCount() == 1
                                elif study == "View Selector":
                                    lab.surface.activate_mode("Tree")
                                    assert lab.surface.listing.topLevelItemCount() == 4
                                elif study == "Before & After":
                                    lab.surface.slider.setValue(68)
                                    assert lab.surface.slider.value() == 68
                                elif study == "More Actions":
                                    more = next(
                                        b
                                        for b in panel.findChildren(QPushButton)
                                        if b.text() == "More Actions"
                                    )
                                    more.click()
                                    assert (
                                        panel.findChild(
                                            QFrame, "floating"
                                        ).maximumHeight()
                                        > 0
                                    )
                            assert not lab.surface.grab().isNull()
                            if study == "Contents":
                                assert (
                                    bool(lab.surface.findChild(QWidget, "breakdown"))
                                    == lab.surface.proposed
                                )
                            print(theme, name, study, mode.text(), variant)
            lab.library.setCurrentIndex(1)
            for j, name in enumerate(SCENES, start=len(SCREENS)):
                lab.nav.setCurrentRow(j)
                app.processEvents()
                for b in lab.buttons:
                    b.click()
                assert not lab.grab().isNull()
                item = lab.nav.item(j)
                assert lab.scene == name and lab.title.text() == name.title()
                assert not item.icon().pixmap(24, 24).isNull(), name
                assert not lab.badge.pixmap().isNull(), name
                assert lab.nav.horizontalScrollBar().maximum() == 0, name
                if name == "Code comparison":
                    assert "+     image" in lab.diff.toPlainText()
                print(theme, name, round(lab.paint_ms, 2))
            lab.library.setCurrentText("Component Library")
            for name, (_, _, _, titles) in LIBRARIES.items():
                lab.find.setText(name)
                app.processEvents()
                app.sendPostedEvents(None, QEvent.DeferredDelete)
                assert lab.scene == name and isinstance(lab.dynamic, Gallery)
                assert [card.accessibleName() for card in lab.dynamic.cards] == list(
                    titles
                )
                assert lab.dynamic.horizontalScrollBar().maximum() == 0, name
                assert all(
                    card.isVisible() and not card.grab().isNull()
                    for card in lab.dynamic.cards
                )
                print(theme, name, *titles)
    else:
        sys.exit(app.exec())
