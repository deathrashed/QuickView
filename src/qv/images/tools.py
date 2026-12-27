"""Still image exports run in the worker. The viewer handles decoded pixels only."""
from collections import Counter
from functools import partial
from itertools import islice
import os
from pathlib import Path
from string import Template

from qv.desktop import theme
from qv.preview import gauges
from qv.preview.dialogs import PromptDialog
from qv.preview.image_views import ImageView
from PySide6.QtCore import QBuffer, QEvent, QIODevice, QObject, QLineF, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush, QColor, QIcon, QImage, QImageWriter, QPainter, QPen, QPixmap, QTransform,
)
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QGraphicsItem, QGridLayout, QHBoxLayout, QLabel, QListWidget, QSizePolicy,
    QListWidgetItem, QTableWidget, QTableWidgetItem, QWidget,
)


def _optimise(source):
    from xml.dom.minidom import parseString

    data = bytes(source.read(4 * 1024 * 1024 + 1))
    if len(data) > 4 * 1024 * 1024 or b"<!DOCTYPE" in data:
        raise ValueError("Choose an SVG up to 4 MiB without a document type declaration.")
    doc = parseString(data)
    root = doc.documentElement
    if root.localName != "svg" or doc.doctype:
        raise ValueError("Choose a standalone SVG.")

    def trim(element):
        if element.localName in ("text", "style", "script", "foreignObject") or element.getAttribute("xml:space") == "preserve":
            return
        for child in list(element.childNodes):
            if child.nodeType == child.COMMENT_NODE or (
                    child.nodeType == child.TEXT_NODE and not child.data.strip()):
                element.removeChild(child)
            elif child.nodeType == child.ELEMENT_NODE:
                trim(child)

    trim(root)
    result = doc.toxml(encoding="utf-8")
    if len(result) >= len(data):
        raise ValueError("The SVG is already compact.")
    return result


VECTOR_EXPORTS = {f"Export {fmt}": fmt for fmt in ("PNG", "JPEG", "WEBP")}


def _export_size(size, width):
    if size.isEmpty():
        raise ValueError("Could not determine the image dimensions.")
    width = width or size.width()
    height = max(1, round(size.height() * width / size.width()))
    if max(width, height) > 16384 or width * height > 40_000_000:
        raise ValueError("Choose a smaller size, up to 40 megapixels.")
    return QSize(width, height)


def export(source, job):
    """Transform the original in the sandbox, never a scaled thumbnail."""
    from qv.rendering.renderers import decode_image

    action = job["action"]
    if action == "Optimise":
        return _optimise(source)

    width = job.get("width")
    if width is not None and not 1 <= width <= 16384:
        raise ValueError("Choose a width from 1 to 16,384 pixels.")
    if action in VECTOR_EXPORTS:
        from PySide6.QtGui import QImageReader

        if "layers" in job:
            from qv.images.vector import selected_svg

            source = selected_svg(source, job["layers"], job.get("digest"))
        reader = QImageReader(source)
        if bytes(reader.format()) not in (b"svg", b"svgz"):
            raise ValueError("Choose a readable SVG.")
        target = _export_size(reader.size(), width)
        reader.setScaledSize(target)
        image = reader.read()
        if image.size() != target:
            raise ValueError("Could not render the SVG at the requested size.")
    else:
        image, dims = decode_image(source, 16384, 16384)
        if image.isNull() or (not width and dims != f"{image.width()}×{image.height()}"):
            raise ValueError("This image exceeds the full-resolution export limit.")
    if action == "Edit":
        from qv.images.adjust import render
        image = render(image, job["edits"])
    elif action == "Rotate":
        image = image.transformed(QTransform().rotate(job["angle"]))
    elif action == "Flip":
        horizontal = job["axis"] == "Horizontal"
        image = image.transformed(QTransform.fromScale(-1, 1) if horizontal else QTransform.fromScale(1, -1))
    elif width and action not in VECTOR_EXPORTS:
        image = image.scaled(_export_size(image.size(), width), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

    fmt = VECTOR_EXPORTS.get(action, job.get("format", "PNG"))
    if action == "Remove Metadata" or (fmt == "JPEG" and image.hasAlphaChannel()):
        clean = QImage(image.size(), QImage.Format_ARGB32)
        clean.fill(Qt.white if fmt == "JPEG" else Qt.transparent)
        painter = QPainter(clean)
        painter.drawImage(0, 0, image)
        painter.end()
        image = clean
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    if not image.save(buf, fmt):
        raise ValueError("Could not encode this image.")
    if buf.size() > 64 * 1024 * 1024:
        raise ValueError("The exported copy would exceed 64 MiB. Choose a smaller size.")
    return bytes(buf.data())


def _save(window, path, action, edits=None, *, width=None, layers=None, digest=None, copy=False):
    from qv.preview import file_tools
    from qv.app.window import SandboxJob

    shell = window._shell
    job = {"op": "image_export", "action": action}
    if layers is not None:
        job.update(layers=layers, digest=digest)
    fmt = "SVG" if action == "Optimise" else VECTOR_EXPORTS.get(action, "PNG")
    if action == "Edit":
        job["edits"] = edits
    elif action == "Resize" or (action in VECTOR_EXPORTS and not copy):
        tools = getattr(window._shell, "image_tools", None)
        width = int(tools.view.sceneRect().width()) if tools else 1024
        job["width"], ok = PromptDialog.get_int(
            window, "Export Layers" if layers is not None else action,
            "Width in pixels (keep proportions)", min(width, 16384), 1, 16384)
        if not ok:
            return
    elif action in ("Convert", "Export As…"):
        formats = {bytes(f).decode().upper() for f in QImageWriter.supportedImageFormats()}
        choices = [f for f in ("PNG", "JPEG", "WEBP", "TIFF", "BMP") if f in formats]
        fmt, ok = PromptDialog.get_item(window, action, "Format", choices)
        if not ok:
            return
        job["format"] = fmt
        if action == "Export As…":
            job["width"], ok = PromptDialog.get_int(
                window, action, "Width in pixels (keeps proportions)", min(width, 16384), 1, 16384)
            if not ok:
                return
    elif action == "Rotate":
        angles = {"90° Right": 90, "90° Left": -90, "180°": 180}
        choice, ok = PromptDialog.get_item(window, action, "Rotation", list(angles))
        if not ok:
            return
        job["angle"] = angles[choice]
    elif action == "Flip":
        job["axis"], ok = PromptDialog.get_item(window, action, "Axis", ["Horizontal", "Vertical"])
        if not ok:
            return

    if shell is not window._shell:
        return
    data = bytearray()

    def done(ok, error):
        if window._action_job is not task:
            return
        window._action_job = None
        if not ok or not data:
            window.notify(error[:300] or "Could not create a copy.", "failure")
            return
        if copy:
            from PySide6.QtGui import QGuiApplication

            image = QImage.fromData(bytes(data))
            if not image.isNull():
                QGuiApplication.clipboard().setImage(image)
                window.notify("Layer artwork copied")
            return
        suffix = {"Edit": "edited", "Rotate": "rotated", "Flip": "flipped", "Resize": "resized",
                  "Optimise": "optimised", "Remove Metadata": "clean"}.get(action, "copy")
        if layers is not None:
            suffix = "layers"
        file_tools.save_copy(window, path, f"{Path(path).stem}-{suffix}.{fmt.lower()}", data)

    if window._action_job:
        window._action_job.cancel()
    window.notify("Preparing copy…", "info")
    task = window._action_job = SandboxJob(window.pool, path, job, data.extend, done, window)


def actions(window, path):
    if window.current_kind not in ("image", "svg"):
        return []
    tools = getattr(window._shell, "image_tools", None)
    result = []
    if window.current_kind == "svg":
        result.extend([("Export PNG", partial(_save, window, path, "Export PNG")),
                       ("Copy SVG", lambda: window._copy_contents(path)),
                       ("Optimise", partial(_save, window, path, "Optimise"))])
    if tools:
        if len(window.selection) == 2 and all(_is_image(p) for p in window.selection):
            result.append(("Compare Images", tools.compare))
        result.extend([("Copy Colour", tools.pick), ("Change Background", tools.background),
                       ("Filmstrip", tools.toggle_strip)])
        result.extend((label, partial(_save, window, path, label))
                      for label in ("Rotate", "Flip", "Resize", "Convert", "Remove Metadata"))
    return result


def _is_image(path):
    from qv.app.window import SETTINGS, _guess_mime
    from qv.desktop import config

    return not config.sensitive(path, SETTINGS) and _guess_mime(path).startswith("image/") and os.path.isfile(path)


def _neighbours(path):
    """Check file type and stat only until the adjacent strip is full."""
    from qv.app.window import _siblings

    entries, index = _siblings(path)
    if index is None:
        return []
    try:
        def nearby(indices):
            for i in indices:
                item = entries[i]
                if not item.is_symlink() and _is_image(item.path):
                    yield item.path

        before = list(islice(nearby(range(index - 1, -1, -1)), 12))
        after = list(islice(nearby(range(index + 1, len(entries))), 12))
        return before[::-1] + [path] + after
    except OSError:
        return []


def attach(window, shell, view, path):
    from qv.app.window import SETTINGS
    from qv.desktop import config
    from qv.preview.views import control_icon

    tools = shell.image_tools = _ImageTools(window, shell, view, path)
    tools.set_background(SETTINGS["image_background"])
    if isinstance(view, ImageView) and view.item.pixmap().hasAlphaChannel():
        grid = shell.bar.add_button("", "Checkerboard", checkable=True)
        grid.setIcon(control_icon("blocks", window.theme["text"]))
        grid.setChecked(SETTINGS["image_background"] in ("panel", "checker"))

        def show_grid(on):
            SETTINGS["image_background"] = "panel" if on else "plain"
            config.save({"image_background": SETTINGS["image_background"]}, config.CONFIG_FILE)
            tools.set_background(SETTINGS["image_background"])

        grid.toggled.connect(show_grid)
    if window.current_kind == "svg":
        from PySide6.QtWidgets import QMenu

        button = shell.bar.add_button("Export", "Export SVG Artwork")
        button.setFixedWidth(button.fontMetrics().horizontalAdvance("Export") + 34)
        menu = QMenu(button)
        button.setMenu(menu)
        formats = {bytes(f).decode().upper() for f in QImageWriter.supportedImageFormats()}
        for action, fmt in VECTOR_EXPORTS.items():
            if fmt in formats:
                menu.addAction(action, partial(_save, window, path, action))
        menu.addAction("Optimise SVG", partial(_save, window, path, "Optimise"))
    if window.current_kind == "image":
        edit = shell.bar.add_button("Edit Image", "Crop, Annotate and Adjust Colours")
        edit.setFixedWidth(edit.fontMetrics().horizontalAdvance("Edit Image") + 22)
        def begin():
            from qv.images.adjust import Editor

            if shell.segmented:
                shell.activate_mode("Image")
                shell.segmented.hide()
            was_open = shell.side_btn.isChecked()
            edit.hide()
            shell.side_btn.setChecked(True)
            shell.side_btn.hide()
            shell.zoom.hide()
            view.hide()
            editor = Editor(window, view.item.pixmap().toImage())
            shell._body.addWidget(editor.canvas, 1)
            shell.set_side(editor, beside=True)

            def finish(save=False):
                editor.canvas.hide()
                editor.canvas.deleteLater()
                shell.set_side(shell.inspector)
                editor.deleteLater()
                shell.side_btn.setChecked(was_open)
                shell.side_btn.show()
                if shell.segmented:
                    shell.segmented.show()
                edit.show()
                view.show()
                shell.zoom.show()
                if save:
                    _save(window, path, "Edit", editor.edits)

            editor.buttons.rejected.connect(finish)
            editor.buttons.accepted.connect(lambda: finish(True))
        edit.clicked.connect(begin)
    if getattr(window, "_filmstrip", SETTINGS["image_filmstrip"]):
        tools.toggle_strip()


class _Histogram(QWidget):
    """RGB distribution of a bounded sample of the already decoded preview."""

    # These swatches identify the actual RGB channels on both light and dark panels.
    labels = (("Red", "#f16d73"), ("Green", "#4dc790"), ("Blue", "#62a7ff"))

    def __init__(self, view, theme):
        super().__init__()
        self.setObjectName("histogram")
        self.setAccessibleName("RGB Histogram")
        self.setMouseTracking(True)
        self.index = None
        self.grid = QColor(theme["text_muted"])
        self.grid.setAlpha(55)
        self.view = view
        self.foreground = QColor(theme["text_bright"])
        self.channels = []

    def showEvent(self, event):
        super().showEvent(event)
        pix = self.view.item.pixmap()
        if max(pix.width(), pix.height()) > 384:
            pix = pix.scaled(384, 384, Qt.KeepAspectRatio)
        image = pix.toImage().convertToFormat(QImage.Format_RGBA8888)
        data = bytes(image.constBits())
        rgb = [data[c::4] for c in range(3)]
        self.channels = [Counter(channel) for channel in rgb]
        if len(self.labels) == 4:
            # Rec. 709 luma from the same bounded preview sample as the RGB channels.
            self.channels.append(Counter((2126*r + 7152*g + 722*b + 5000) // 10000
                                         for r, g, b in zip(*rgb)))

    def mouseMoveEvent(self, event):
        self.index = max(0, min(255, round(255 * (event.position().x() - 24) / max(1, self.width() - 48))))
        self.update()

    def leaveEvent(self, event):
        self.index = None
        self.update()

    def paintEvent(self, event):
        import math
        from PySide6.QtGui import QLinearGradient, QPainterPath
        from PySide6.QtCore import QPointF

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        area = QRectF(self.rect()).adjusted(24, 10, -24, -36)
        height, unit = area.height()/3, area.width()/255
        for row, (counts, (label, colour)) in enumerate(zip(self.channels, self.labels)):
            top = area.y()+height*row
            box = QRectF(area.x(), top+27, area.width(), height-36)
            p.setPen(Qt.NoPen)
            ink = QColor(colour)
            p.setBrush(ink)
            p.drawEllipse(QPointF(area.x()+5, top+14), 4, 4)
            p.setPen(self.foreground)
            p.drawText(int(area.x()+17), int(top+18), label)
            total = max(1, sum(counts.values()))
            mean = sum(k*v for k, v in counts.items())/total
            detail = (f"Mean  {mean:.1f}    ·    Peak  {max(counts,key=counts.get, default=0)}"
                      if self.index is None else f"Level {self.index}    ·    {counts[self.index]:,} pixels    ·    {counts[self.index]/total:.1%}")
            p.drawText(QRectF(area.x(), top, area.width(), 26), Qt.AlignRight | Qt.AlignVCenter, detail)
            if box.height() < 4:
                continue
            p.setPen(self.grid)
            for i in range(5):
                x = box.left()+box.width()*i/4
                y = box.top()+box.height()*i/4
                p.drawLine(QLineF(x, box.top(), x, box.bottom()))
                p.drawLine(QLineF(box.left(), y, box.right(), y))
            scale = box.height()/math.log1p(max(counts.values(), default=1))
            curve = QPainterPath(box.bottomLeft())
            for index in range(256):
                curve.lineTo(box.left()+index*unit, box.bottom()-math.log1p(counts[index])*scale)
            curve.lineTo(box.bottomRight())
            gradient = QLinearGradient(box.topLeft(), box.bottomLeft())
            ink.setAlpha(185)
            gradient.setColorAt(0, ink)
            ink.setAlpha(28)
            gradient.setColorAt(1, ink)
            p.fillPath(curve, gradient)
            p.strokePath(curve, QPen(QColor(colour), 1.4))
            if self.index is not None:
                x = box.left()+self.index*unit
                p.setPen(self.foreground)
                p.drawLine(QLineF(x, box.top(), x, box.bottom()))
        p.setPen(self.foreground)
        for label, align in (("0", Qt.AlignLeft), ("Sampled RGB · Log Scale", Qt.AlignHCenter), ("255", Qt.AlignRight)):
            p.drawText(self.rect().adjusted(24, 0, -24, -12), align | Qt.AlignBottom, label)
        p.end()


class InspectorHistogram(_Histogram):
    """Overlay four-level bins so each sample remains selectable in a narrow inspector."""

    def __init__(self, insp, view):
        super().__init__(view, insp.theme)
        self.labels = (*self.labels, ("Luma", insp.theme["active"]))
        self.background = QColor(insp.theme["bg"])
        self.setObjectName("inspectorHistogram")
        self.setFixedHeight(122)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.CrossCursor)
        insp.section("Histogram", "RGB + Luma", hint="Hover or use the arrow keys to inspect sampled pixels.")
        insp._add(self)
        self.readout = insp._add(QLabel(objectName="inspNote"))
        self.readout.setWordWrap(True)
        row = insp._add(QWidget())
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        self.buttons = []
        for label, _ in self.labels:
            button = QCheckBox(" Luma" if label == "Luma" else " " + label[0])
            button.setAccessibleName(label + " Channel")
            button.setToolTip(button.accessibleName())
            button.setChecked(True)
            theme.set_theme_style(button, Template("QCheckBox { color: $text; }"), insp.theme)
            button.toggled.connect(self.describe)
            layout.insertWidget(0 if label == "Luma" else layout.count(), button)
            self.buttons.append(button)

    def showEvent(self, event):
        super().showEvent(event)
        self.channels = [[sum(counts[i + j] for j in range(4)) for i in range(0, 256, 4)]
                         for counts in self.channels]
        self.describe()

    def describe(self):
        i = self.index
        if not any(b.isChecked() for b in self.buttons):
            text = "Select a channel"
        elif i is None:
            text = f"{sum(self.channels[0]):,} sampled pixels"
        else:
            levels = "   ".join(f"{c} {data[i]:,}" for c, data, b in zip(("R", "G", "B", "Luma"), self.channels, self.buttons)
                                if b.isChecked())
            text = f"{i * 4}–{i * 4 + 3}   {levels}"
        self.readout.setText(text)
        self.setAccessibleDescription(text)
        self.update()

    def event(self, event):
        if event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress):
            i = self.index or 0
            keys = {Qt.Key_Left: max(0, i - 1), Qt.Key_Right: min(63, i + 1),
                    Qt.Key_Home: 0, Qt.Key_End: 63}
            if event.key() in keys:
                event.accept()
                if event.type() == QEvent.KeyPress:
                    self.index = keys[event.key()]
                    self.describe()
                return True
        return super().event(event)

    def mouseMoveEvent(self, event):
        self.index = max(0, min(63, round(63 * event.position().x() / max(1, self.width() - 1))))
        self.describe()

    def leaveEvent(self, event):
        self.index = None
        self.describe()

    def paintEvent(self, event):
        from PySide6.QtGui import QLinearGradient, QPainterPath

        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            border = QPainterPath()
            border.addRoundedRect(box, 7, 7)
            p.fillPath(border, self.background)
            p.setClipPath(border)
            x, y = box.width() / 63, box.bottom()
            for counts, (label, colour), button in zip(self.channels, self.labels, self.buttons):
                if not button.isChecked():
                    continue
                scale = (box.height() - 9) / max(1, max(counts))
                path = QPainterPath(QPointF(box.left(), y - counts[0] * scale))
                for j, count in enumerate(counts[1:], 1):
                    path.lineTo(box.left() + j * x, y - count * scale)
                ink = QColor(colour)
                if label == "Luma":
                    gradient = QLinearGradient(box.bottomLeft(), box.topLeft())
                    gradient.setColorAt(0, QColor(theme.TABASCO))
                    gradient.setColorAt(.5, QColor(theme.BLAZE))
                    gradient.setColorAt(1, QColor(theme.TURBO))
                    p.strokePath(path, QPen(QBrush(gradient), 2))
                    gradient.setColorAt(0, QColor(0, 0, 0, 0))
                    fill = QBrush(gradient)
                else:
                    ink.setAlpha(105 if self.buttons[-1].isChecked() else 220)
                    p.strokePath(path, QPen(ink, 1.25))
                    ink.setAlpha(22)
                    fill = QBrush(ink)
                path.lineTo(box.bottomRight())
                path.lineTo(box.bottomLeft())
                p.fillPath(path, fill)
            if self.index is not None:
                p.setPen(self.foreground)
                cursor = box.left() + self.index * x
                p.drawLine(QLineF(cursor, box.top(), cursor, y))
            p.setClipping(False)
            p.strokePath(border, QPen(self.foreground if self.hasFocus() else self.grid, 1))


def exif_tags(tags):
    """Keep readable values only. Skip MakerNotes, embedded buffers and IFD offsets."""
    import re
    result = {}
    for name, value in tags.items():
        if not isinstance(name, str) or name in ("ExifOffset", "GPSInfo", "InteroperabilityOffset"):
            continue
        if isinstance(value, (str, int, float)):
            text = str(value)[:512].strip()
            if text:
                result[re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)] = text
        if len(result) >= 128:
            break
    return result


def populate_exif(table, meta):
    fields = (("camera", "Camera"), ("lens", "Lens"), ("taken", "Taken"),
              ("exposure", "Exposure"), ("aperture", "Aperture"), ("iso", "ISO"),
              ("focal", "Focal Length"), ("gps", "Location"), ("artist", "Artist"),
              ("copyright", "Copyright"), ("software", "Software"), ("icc", "Colour Profile"))
    rows = [(label, str(meta[key])) for key, label in fields if meta.get(key)]
    summary = dict(rows)
    rows.extend((label, value) for label, value in sorted(meta.get("tags", {}).items())
                if label not in summary)
    rows = rows or [("EXIF", "No camera metadata available")]
    table.setRowCount(len(rows))
    for row, pair in enumerate(rows):
        for col, text in enumerate(pair):
            table.setItem(row, col, QTableWidgetItem(text))
    table.resizeColumnsToContents()
    table.resizeRowsToContents()


class _Channels(QWidget):
    """Show intensity per channel with a shared scale and no colour tint."""

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.panels = []
        grid = QGridLayout(self)
        for i, name in enumerate(("Red", "Green", "Blue", "Alpha")):
            label = QLabel()
            label.setObjectName(name)
            label.setAccessibleName(name)
            label.setAlignment(Qt.AlignCenter)
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
            self.panels.append(label)
            row, col = divmod(i, 2)
            grid.addWidget(label, row * 2, col)
            grid.setRowStretch(row * 2, 1)
            grid.addWidget(QLabel(name), row * 2 + 1, col, Qt.AlignCenter)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()

    def refresh(self):
        pixmap = self.view.item.pixmap()
        width = min(640, max(1, self.width() // 2 - 18))
        height = min(640, max(1, self.height() // 2 - 48))
        image = pixmap.scaled(width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation).toImage()
        if image.isNull():
            return
        image = image.convertToFormat(QImage.Format_RGBA8888)
        pixels = bytes(image.constBits())
        for i, panel in enumerate(self.panels):
            plane = pixels[i::4]
            result = QImage(plane, image.width(), image.height(), image.width(), QImage.Format_Grayscale8)
            panel.setPixmap(QPixmap.fromImage(result.copy()))


def raw_mode(window, shell, stack, path, mode):
    """Fetch a camera JPEG or EXIF independently of LightCraft's developed image."""
    import json
    from qv.app.window import SandboxJob
    from qv.preview.views import ImageView

    if not hasattr(shell, "raw_pages"):
        shell.raw_pages = {}
        shell.raw_jobs = []
    if mode in shell.raw_pages:
        stack.setCurrentWidget(shell.raw_pages[mode])
        return
    pending = QLabel("Reading camera data…")
    pending.setAlignment(Qt.AlignCenter)
    stack.addWidget(pending)
    shell.raw_pages[mode] = pending
    stack.setCurrentWidget(pending)
    frames = []

    def done(ok, error):
        if window._shell is not shell:
            return
        shell.raw_jobs.remove(job)
        data = frames[0] if ok and frames else None
        pending.setText("No embedded preview available" if mode == "Embedded" else "No EXIF available")
        if not data:
            return
        if mode == "Embedded":
            w, h = int.from_bytes(data[:2], "big"), int.from_bytes(data[2:4], "big")
            if not (0 < w <= 1280 and 0 < h <= 1280 and len(data) == 4 + w * h * 4):
                return
            image = QImage(data[4:], w, h, QImage.Format_RGBA8888)
            panel = ImageView(QPixmap.fromImage(image), "", window.theme)
        else:
            panel = _exif_table(window.theme)
            populate_exif(panel, json.loads(data))
        stack.addWidget(panel)
        shell.raw_pages[mode] = panel
        if stack.currentWidget() is pending:
            stack.setCurrentWidget(panel)
        stack.removeWidget(pending)
        pending.deleteLater()

    request = dict(op="av_info", kind="embedded" if mode == "Embedded" else "photo")
    job = SandboxJob(window.pool, path, request, frames.append, done, window)
    shell.raw_jobs.append(job)


def _exif_table(colours=None):
    if colours is None:
        colours = theme.QUICKLOOK
    table = QTableWidget(0, 2)
    table.setTabKeyNavigation(False)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.setHorizontalHeaderLabels(["Property", "Value"])
    table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    theme.set_theme_style(table, Template("""
        QTableWidget { background: $bg; color: $text; border: 1px solid $border;
            border-radius: $radius_btn; selection-background-color: $active; selection-color: $on_active; }
        QTableWidget::item { padding: 4px 10px; }
    """), colours)
    table.horizontalHeader().setStretchLastSection(True)
    table.verticalHeader().hide()
    table.setShowGrid(False)
    return table


def photo_modes(shell, view):
    chart = _Histogram(view, shell.theme)
    table = shell.exif = _exif_table(shell.theme)
    channels = _Channels(view) if "Channels" in shell.available_modes else None
    for widget in (chart, table, channels):
        if widget is None:
            continue
        shell._body.addWidget(widget, 1)
        widget.hide()

    def change(mode):
        view.setVisible(mode == "Image")
        shell.zoom.setVisible(mode == "Image")
        chart.setVisible(mode == "Histogram")
        if channels:
            channels.setVisible(mode == "Channels")
            if mode == "Channels":
                channels.refresh()
        table.setVisible(mode == "EXIF")
        if mode == "EXIF":
            table.resizeRowsToContents()

    shell.mode_changed.connect(change)


def clear(shell):
    for job in getattr(shell, "raw_jobs", ()):
        job.cancel()
    tools = getattr(shell, "image_tools", None)
    if tools:
        for task in (tools.strip_job, tools.compare_job):
            if task:
                task.cancel()
        shell.image_tools = None


def print_size(window, insp, width, height):
    if not all(type(n) is int and n > 0 for n in (width, height)):
        return
    path = window.current_path

    def dimensions(preset):
        ppi = int(preset.split()[0])
        w, h = width / ppi, height / ppi
        metric = f"{w * 25.4:.4g} × {h * 25.4:.4g} mm"
        imperial = f"{w:.4g} × {h:.4g} in"
        insp.kv("Metric", metric)
        insp.kv("Imperial", imperial)

    insp.section("Print Size", hint="Physical dimensions at the selected pixels per inch, without resampling")
    insp.breakdown("Print Resolution", ("300 PPI", "240 PPI", "150 PPI"), dimensions)
    insp.file_actions([("Export As…", lambda: _save(window, path, "Export As…", width=width))])


def palette(insp, shell):
    from qv.preview.action_ui import FramedButton

    tools = getattr(shell, "image_tools", None)
    if not tools:
        return
    colours = tools.colours
    if not colours:
        return
    insp.section("Palette", hint="Copy a swatch or pick a colour from the image")
    sample = FramedButton(objectName="colourSample", tint=False)
    sample.setFixedHeight(24)
    sample.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    sample.setCursor(Qt.PointingHandCursor)
    sample.clicked.connect(lambda: tools.copy_colour(tools.selected_colour))
    buttons = []

    def refresh():
        colour = tools.selected_colour
        sample.setText(tools.colour_text(colour))
        sample.setAccessibleName("Copy " + sample.text())
        sample.setToolTip(sample.accessibleName())
        chip = QPixmap(14, 14)
        chip.fill(QColor(colour))
        sample.setIcon(QIcon(chip))
        for swatch, value in zip(buttons, colours):
            swatch.setChecked(value == colour)
            swatch.setToolTip(tools.colour_text(value))
            swatch.setAccessibleName("Copy " + swatch.toolTip())

    def switch(index):
        tools.colour_format = index
        refresh()

    insp.switch("Copy Colour As", ("HEX", "RGB", "HSL"), switch, tools.colour_format)
    sample.setProperty("variant", "secondary")
    theme.set_theme_style(sample, Template("""
        #colourSample { background: $surface; color: $text; border-radius: $radius_btn;
            border: 1px solid $border; font-size: 12px; padding: 0; }
        #colourSample:hover { background: $btn_hover; }
        #colourSample:focus { border-color: $ring; }
    """), insp.theme)
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(3)
    for colour, share in tools.shares:  # as wide as its part of the picture
        button = FramedButton(radius=6, tint=False, checkable=True)
        button.setFixedHeight(24)
        button.setMinimumWidth(24)
        button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        buttons.append(button)
        button.setProperty("variant", "outline")
        theme.set_theme_style(button, Template(f"""
            QPushButton {{ background: {colour}; border-radius: $radius_btn; border: 2px solid $bg_alt; }}
            QPushButton:focus {{ border-color: $ring; }}
        """), insp.theme)
        button.clicked.connect(partial(tools.copy_colour, colour))
        layout.addWidget(button, max(1, round(share * 100)))
    pick = FramedButton("Pick", radius=4)
    pick.setProperty("variant", "outline")
    theme.set_theme_style(pick, Template("""
        QPushButton { min-width: 0; padding: 3px 7px; background: $bg; color: $text;
            border: 1px solid $border; border-radius: $radius_btn; }
        QPushButton:hover { background: $btn_hover; }
        QPushButton:focus { border-color: $ring; }
    """), insp.theme)
    pick.setAccessibleName("Pick Colour")
    pick.setToolTip("Magnify a preview pixel and copy its colour")
    pick.clicked.connect(tools.pick)
    def copy_palette():
        lines = ["# Image Palette", "", "## Source", Path(tools.path).name, "", "## Colours"]
        for value in colours:
            colour = QColor(value)
            lines.append(f"- {value} · RGB({colour.red()}, {colour.green()}, {colour.blue()})")
        tools.window._copy_text("\n".join(lines), "Palette copied")

    layout.addWidget(insp._copy_button("Copy Palette", copy_palette, path=True))
    insp._add(row)
    insp._row(sample, pick)
    tools.colour_changed.connect(refresh)
    sample.destroyed.connect(lambda: tools.colour_changed.disconnect(refresh))
    refresh()


def _shares(pix):
    """The picture's main colours, each with the fraction of it they cover."""
    sample = pix.scaled(48, 48, Qt.KeepAspectRatio).toImage()
    counts = Counter()
    for y in range(sample.height()):
        for x in range(sample.width()):
            colour = sample.pixelColor(x, y)
            if colour.alpha() >= 128:
                counts[colour.rgb()] += 1
    bands = {}  # near-identical shades count as one, named after the most common
    for rgb, count in counts.most_common():
        name, total = bands.get(rgb & 0xE0E0E0, (QColor.fromRgb(rgb).name().upper(), 0))
        bands[rgb & 0xE0E0E0] = (name, total + count)
    top = sorted(bands.values(), key=lambda band: -band[1])[:6]
    covered = sum(count for _, count in top) or 1
    return [(colour, count / covered) for colour, count in top]


def shape(insp, width, height, size):
    """The picture's proportions as a frame, and how big it is for its pixels."""
    insp._add(gauges.Frame(width, height, insp.theme))
    pixels = width * height
    meters = [("Megapixels", f"{pixels / 1_000_000:.1f} MP", pixels / 33_200_000)]  # full at 8K
    if size:
        meters.append(("Bytes per pixel", f"{size / pixels:.2f}", size / pixels / 4))
    for label, shown, fraction in meters:
        row, _ = insp.meter_row(label, shown, min(fraction, 1), colour=insp.theme["active"])
        insp._add(row)


class PixelLoupe(QWidget):
    """Inspect the decoded preview without sampling overlays or desktop pixels."""

    def __init__(self, view, window):
        super().__init__(view.viewport(), objectName="pixelLoupe")
        self.view = view
        self.preview_window = window
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAccessibleName("Pixel Magnifier")
        self.setFixedSize(120, 146)
        self.hide()

    def sample(self, x, y):
        pix = self.view.item.pixmap()
        self.pixel_x = min(max(0, x), pix.width() - 1)
        self.pixel_y = min(max(0, y), pix.height() - 1)
        self.colour = pix.copy(self.pixel_x, self.pixel_y, 1, 1).toImage().pixelColor(0, 0).name().upper()
        self.setAccessibleDescription(f"{self.colour} · {self.pixel_x}, {self.pixel_y}")
        pos = self.view.mapFromScene(self.view.item.mapToScene(QPointF(self.pixel_x + .5, self.pixel_y + .5)))
        area = self.parentWidget().rect()
        left = pos.x() + 18 if pos.x() + 18 + self.width() <= area.width() else pos.x() - 18 - self.width()
        self.move(max(0, left), max(0, min(pos.y() - 60, area.height() - self.height())))
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, event):
        colours = self.preview_window.theme
        with QPainter(self) as painter:
            painter.setPen(QColor(colours["border"]))
            painter.setBrush(QColor(colours["surface"]))
            painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 8, 8)
            # Clamp the source rectangle so the crosshair stays centred at image edges.
            pix = self.view.item.pixmap()
            src = QRect(self.pixel_x - 4, self.pixel_y - 4, 9, 9)
            clip = src.intersected(pix.rect())
            painter.drawPixmap(QRect(6 + 12 * (clip.x() - src.x()), 6 + 12 * (clip.y() - src.y()),
                                     12 * clip.width(), 12 * clip.height()), pix, clip)
            painter.setPen(QColor(0, 0, 0, 60))
            for i in range(6, 115, 12):
                painter.drawLine(i, 6, i, 114)
                painter.drawLine(6, i, 114, i)
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(Qt.black, 3))
            painter.drawRect(54, 54, 12, 12)
            painter.setPen(Qt.white)
            painter.drawRect(54, 54, 12, 12)
            painter.fillRect(10, 122, 14, 14, QColor(self.colour))
            painter.setPen(QColor(colours["text"]))
            painter.drawText(QRect(25, 115, 90, 28), Qt.AlignCenter, self.colour)


class _ImageTools(QObject):
    colour_changed = Signal()

    def colour_text(self, value):
        c = QColor(value)
        if self.colour_format == 1:
            return f"rgb({c.red()}, {c.green()}, {c.blue()})"
        if self.colour_format == 2:
            h, s, light, _ = c.getHslF()
            return f"hsl({round(max(h, 0)*360) % 360}, {s:.0%}, {light:.0%})"
        return value

    def copy_colour(self, value):
        self.selected_colour = value
        self.colour_changed.emit()
        self.window._copy_text(self.colour_text(value), "Colour copied")

    def __init__(self, window, shell, view, path):
        super().__init__(shell)
        self.window, self.shell, self.view, self.path = window, shell, view, path
        self.shares = _shares(view.item.pixmap())
        self.colours = [colour for colour, _ in self.shares]
        self.colour_format = 0
        self.selected_colour = self.colours[0] if self.colours else None
        self.strip = self.strip_job = self.compare_job = self.overlay = None
        self.picking = False
        self.loupe = PixelLoupe(view, window)
        view.installEventFilter(self)
        self.photo_label = QLabel(view.viewport())
        self.photo_label.setObjectName("photoOverlay")
        self.photo_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.photo_label.setTextFormat(Qt.PlainText)
        theme.set_theme_style(self.photo_label, Template("""
            #photoOverlay { background: $surface; color: $text; padding: 6px 10px;
                border: 1px solid $border; border-radius: $radius_btn; }
        """), window.theme)
        self.photo_label.hide()
        view.viewport().installEventFilter(self)

    def set_photo_label(self, meta, dims):
        from qv.app.window import SETTINGS
        parts = [os.path.basename(self.path), dims]
        for field in ("camera", "focal", "exposure", "aperture", "iso"):
            if meta.get(field):
                value = str(meta[field])[:48]
                parts.append("ISO " + value if field == "iso" else value)
        self.photo_label.setText("  ·  ".join(parts).replace("\n", " "))
        self._place_photo_label()
        self.photo_label.setVisible(self.window._fullscreen and SETTINGS["image_overlay"] == "on")

    def _place_photo_label(self):
        area = self.view.viewport().rect().adjusted(12, 12, -12, -12)
        self.photo_label.setMaximumWidth(max(1, area.width()))
        self.photo_label.adjustSize()
        self.photo_label.move(12, max(0, area.bottom() - self.photo_label.height()))

    def _show_image(self):
        if self.view.isHidden():
            self.shell.activate_mode("Image")

    def background(self):
        choices = ["Panel", "Checkerboard", "White", "Black", "Custom"]
        choice, ok = PromptDialog.get_item(self.window, "Change Background", "Background", choices)
        if not ok or self.window._shell is not self.shell:
            return
        if choice == "Custom":
            colour = QColorDialog.getColor(parent=self.window, title="Custom Background")
            if not colour.isValid() or self.window._shell is not self.shell:
                return
            self.view.setBackgroundBrush(colour)
        else:
            self.set_background(choice.lower())
        self._show_image()

    def set_background(self, key):
        from qv.app.window import SETTINGS
        side = SETTINGS["checker_size"]
        # The transparency reference follows the chosen checker preset independently of the panel.
        a, b = {"neutral": ("#cccccc", "#ffffff"), "dark": ("#232323", "#404040"),
                "light": ("#ececec", "#ffffff")}[SETTINGS["checker_theme"]]
        tile = QPixmap(2 * side, 2 * side)
        tile.fill(QColor(a))
        painter = QPainter(tile)
        painter.fillRect(0, 0, side, side, QColor(b))
        painter.fillRect(side, side, side, side, QColor(b))
        painter.end()
        # "panel" keeps the plain surround, with squares only where the picture is see-through.
        if isinstance(self.view, ImageView):
            self.view.checker = QBrush(tile) if key == "panel" else None
        if key.startswith("checker"):
            self.view.setBackgroundBrush(QBrush(tile))
        else:
            self.view.setBackgroundBrush(QColor(self.window.theme["bg"] if key in ("panel", "plain") else key))
        self.view.viewport().update()

    def pick(self):
        self._show_image()
        if self.compare_job:
            self.compare_job.cancel()
            self.compare_job = None
        if self.overlay:
            self.stop()
        viewport = self.view.viewport()
        if not self.picking:
            self.tracking = viewport.hasMouseTracking()
        self.picking = True
        viewport.setMouseTracking(True)
        viewport.setCursor(Qt.CrossCursor)
        self.view.setFocus()
        pos = self.view.item.mapFromScene(self.view.mapToScene(viewport.rect().center()))
        self.loupe.sample(int(pos.x()), int(pos.y()))
        self.shell.status.set_parts(["Click or press Enter to copy · Arrows to move · Esc to cancel"])

    def stop(self):
        if self.overlay:
            self.view.scene().removeItem(self.overlay)
            self.overlay = None
        if self.picking:
            self.loupe.hide()
            self.view.viewport().setMouseTracking(self.tracking)
            self.picking = False
        self.view.viewport().setCursor(Qt.OpenHandCursor)
        self.shell.status.set_parts()
        self.shell.zoom.show()

    def eventFilter(self, obj, event):
        if obj is self.view:
            if self.picking and event.type() == QEvent.Hide:
                self.stop()
            if self.picking and event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress):
                steps = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
                key = event.key()
                if key in steps or key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
                    event.accept()
                    if event.type() == QEvent.KeyPress:
                        if key in steps:
                            dx, dy = steps[key]
                            self.loupe.sample(self.loupe.pixel_x + dx, self.loupe.pixel_y + dy)
                        else:
                            if key != Qt.Key_Escape and self.loupe.isVisible():
                                self.copy_colour(self.loupe.colour)
                            self.stop()
                    return True
            return False
        if event.type() == QEvent.Resize:
            self._place_photo_label()
        press = event.type() == QEvent.MouseButtonPress
        if self.picking and (press or event.type() == QEvent.MouseMove):
            item = self.view.item
            pos = item.mapFromScene(self.view.mapToScene(event.position().toPoint()))
            if item.boundingRect().contains(pos):
                self.loupe.sample(int(pos.x()), int(pos.y()))
                if press and event.button() == Qt.LeftButton:
                    self.copy_colour(self.loupe.colour)
            else:
                self.loupe.hide()
            if press:
                self.stop()
            return True
        if self.overlay and (press or (event.type() == QEvent.MouseMove and event.buttons() & Qt.LeftButton)):
            if press and event.button() != Qt.LeftButton:
                self.stop()
                return True
            self.overlay.divide(self.view.mapToScene(event.position().toPoint()).x())
            return True
        return False

    def toggle_strip(self):
        from qv.app.window import SandboxJob

        if self.strip:
            self.window._filmstrip = self.strip.isHidden()
            self.strip.setVisible(self.window._filmstrip)
            return
        folder = os.path.dirname(self.path)
        multiple = len(self.window.selection) > 1
        if multiple:
            files = [p for p in self.window.selection if _is_image(p)]
        else:
            files = _neighbours(self.path)
        if self.path not in files or len(files) < 2:
            self.window.notify("No neighbouring images", "info")
            return
        first = max(0, files.index(self.path) - 12)
        paths = files[first:first + 25]
        strip = self.strip = QListWidget()
        strip.setAccessibleName("Filmstrip")
        strip.setViewMode(QListWidget.IconMode)
        strip.setFlow(QListWidget.LeftToRight)
        strip.setWrapping(False)
        strip.setMovement(QListWidget.Static)
        strip.setHorizontalScrollMode(QListWidget.ScrollPerPixel)
        strip.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        strip.setIconSize(QSize(56, 56))
        strip.setGridSize(QSize(68, 64))
        strip.setFixedHeight(76)
        self.shell._body.addWidget(strip)
        pending = []
        for path in paths:
            item = QListWidgetItem(self.window._file_icon(path), "", strip)
            item.setToolTip(os.path.basename(path))
            item.setData(Qt.AccessibleTextRole, os.path.basename(path))
            item.setData(Qt.UserRole, path)
            if path == self.path:
                item.setIcon(QIcon(self.view.item.pixmap()))
                strip.setCurrentItem(item)
                strip.scrollToItem(item, QListWidget.PositionAtCenter)
            elif os.path.dirname(path) == folder:
                pending.append(item)

        def open_item(item):
            target = item.data(Qt.UserRole)
            if target == self.path:
                return
            if multiple:
                self.window.step_sibling(self.window.selection.index(target) - self.window.sel_index)
            else:
                self.window._open_sibling(target)

        strip.itemClicked.connect(open_item)
        self.window._filmstrip = True
        if pending:
            request = {"op": "thumbs", "names": [i.toolTip() for i in pending], "size": 112}

            def frame(data):
                if self.window._shell is self.shell and pending:
                    item = pending.pop(0)
                    pix = QPixmap()
                    if data != b"\0" and pix.loadFromData(data):
                        item.setIcon(QIcon(pix))

            def done(ok, error):
                self.strip_job = None

            self.strip_job = SandboxJob(self.window.pool, folder, request, frame, done, self.window)

    def compare(self):
        from qv.app.window import SandboxJob, image_from_raw

        self._show_image()
        if self.overlay:
            self.stop()
            return
        if self.compare_job:
            return
        self.stop()
        other = self.window.selection[1 - self.window.sel_index]
        request = {"op": "image", "max_w": 2048, "max_h": 2048, "zoom": True}

        def frame(data):
            if self.window._shell is not self.shell or self.compare_job is not job:
                return
            image = image_from_raw(data, self.compare_job.header)
            if image.isNull():
                return
            self.overlay = _Comparison(self.view, QPixmap.fromImage(image))
            self.view.scene().addItem(self.overlay)
            self.view.viewport().setCursor(Qt.SplitHCursor)
            self.shell.status.set_parts(["Drag to compare · Right-click to close"])

        def done(ok, error):
            if self.compare_job is not job:
                return
            self.compare_job = None
            if self.window._shell is self.shell and not self.overlay:
                self.window.notify("Could not compare images", "failure")

        job = self.compare_job = SandboxJob(self.window.pool, other, request, frame, done, self.window)


class _Comparison(QGraphicsItem):
    """Clip the second preview to a draggable divider in original image coordinates."""
    def __init__(self, view, pix):
        super().__init__()
        self.view, self.pix = view, pix
        self.rect = view.sceneRect()
        self.target = QRectF(pix.rect())
        self.target.setSize(self.target.size().scaled(self.rect.size(), Qt.KeepAspectRatio))
        self.target.moveCenter(self.rect.center())
        self.xpos = self.rect.center().x()
        self.setZValue(1)

    def boundingRect(self):
        return self.rect

    def divide(self, x):
        self.xpos = min(max(x, 0), self.rect.width())
        self.update()

    def paint(self, painter, option, widget):
        clip = QRectF(self.rect)
        clip.setLeft(self.xpos)
        painter.save()
        painter.setClipRect(clip, Qt.IntersectClip)
        painter.fillRect(clip, self.view.backgroundBrush())
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawPixmap(self.target, self.pix, QRectF(self.pix.rect()))
        painter.restore()
        painter.setPen(QPen(Qt.black, 0))
        painter.drawLine(QLineF(self.xpos, 0, self.xpos, self.rect.height()))
        painter.setPen(QPen(Qt.white, 0))
        x = self.xpos + 1 / self.view.transform().m11()
        painter.drawLine(QLineF(x, 0, x, self.rect.height()))
