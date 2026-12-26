"""Sandboxed audio and video tools. FFmpeg sees only the inherited media descriptor."""
from collections import OrderedDict
import os
from pathlib import Path
from string import Template
import tempfile

from PySide6.QtCore import QEvent, QPoint, QProcess, QRect, QTime, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialogButtonBox, QFileDialog, QFormLayout, QInputDialog, QLabel,
    QHBoxLayout, QLineEdit, QProgressDialog, QPushButton, QSizePolicy, QTimeEdit, QToolTip, QVBoxLayout, QWidget,
)

from qv.preview import views
from qv.preview.image_views import ImageCanvas


def subtitle_style(size, colour, opacity):
    return (f"background: rgba(0, 0, 0, {round(opacity * 255 / 100)}); color: {colour}; "
            f"font-size: {size}px; padding: 4px;")


class AlbumArt(ImageCanvas):
    def __init__(self, pix, blur):
        super().__init__(pix)
        self.blur = blur
        self.backdrop = None

    def setPixmap(self, pix):
        if self.blur:
            # Downsample once per cover and let Qt interpolate the background.
            side = max(5, 160 // self.blur)
            self.backdrop = pix.scaled(side, side, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        super().setPixmap(pix)
        self.setMaximumHeight(16777215)  # Qt's "no limit"

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.SmoothPixmapTransform | QPainter.Antialiasing)
        if self.backdrop:
            painter.setOpacity(0.52)
            painter.drawPixmap(self.rect(), self.backdrop)
            painter.setOpacity(1)
        cover = self.pixmap()
        if not cover.isNull():
            box = QRect(QPoint(), cover.deviceIndependentSize().toSize())
            box.moveCenter(self.contentsRect().center())
            path = QPainterPath()
            path.addRoundedRect(box.toRectF(), 9, 9)
            painter.setClipPath(path)
            painter.drawPixmap(box, cover)
        painter.end()


def fill_height(pix):
    """Stretch a quiet recording's waveform to the height a loud one would have."""
    image = pix.toImage()
    middle, rows = image.height() / 2, []
    for y in range(image.height()):
        if any(image.pixelColor(x, y).alpha() > 64 for x in range(image.width())):
            rows.append(y)
    reach = max((abs(y + 0.5 - middle) + 0.5 for y in rows), default=0)
    if reach <= 1 or reach >= middle * 0.9:  # silence stays a line
        return pix
    top = int(middle - reach)
    return pix.copy(0, top, pix.width(), image.height() - 2 * top).scaled(
        pix.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def audio_cover(pix, blur, theme):
    art = AlbumArt(pix, blur)
    art.setObjectName("albumArt")
    art.setMaximumHeight(112)  # until there is a real cover, keep the title beside the symbol
    audio_title = QLabel()
    audio_title.setAlignment(Qt.AlignCenter)
    views.set_theme_style(audio_title, Template("color: $text_bright; font-size: 15px; font-weight: 600;"), theme)
    audio_sub = QLabel("")
    audio_sub.setAlignment(Qt.AlignCenter)
    views.set_theme_style(audio_sub, Template("color: $text_faint; font-size: 12px;"), theme)
    for label in (audio_title, audio_sub):
        label.setTextFormat(Qt.PlainText)
        label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    audio_box = QWidget()
    abox = QVBoxLayout(audio_box)
    abox.setContentsMargins(24, 24, 24, 12)
    abox.setSpacing(8)
    abox.addStretch()
    abox.addWidget(art, 1)
    abox.addWidget(audio_title)
    abox.addWidget(audio_sub)
    abox.addStretch()
    return audio_box, art, audio_title, audio_sub


def command(bwrap, sandbox_flags):
    if not bwrap or not Path("/usr/bin/ffmpeg").is_file():
        return []
    return sandbox_flags(bwrap) + [
        "--", "/usr/bin/ffmpeg", "-nostdin", "-v", "error", "-threads", "2",
        "-protocol_whitelist", "fd", "-fd", "0",
    ]


def _stamp(ms):
    return f"{ms // 60000}:{ms // 1000 % 60:02}.{ms // 100 % 10}"


_session_cues = OrderedDict()


class CuePoints(QWidget):
    """Named positions retained for unchanged files during this session."""

    changed = Signal()

    def __init__(self, slider, theme, path=None, notify=None):
        from qv.preview import action_ui

        super().__init__()
        self.slider = slider
        self.points = {}
        self.notify = notify
        self.header = self.key = None
        if path is not None:
            try:
                path = os.path.realpath(path)
                st = os.stat(path)
                self.key = (path, st.st_mtime_ns, st.st_size)
            except OSError:
                pass
        self.pending = _session_cues.get(self.key, {})
        self.clip = None
        self.theme = theme
        self.rows = QVBoxLayout(self)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.add = action_ui.button("Add Cue", theme, "plus")
        self.add.setObjectName("addCue")
        self.add.setToolTip("Mark the current time for this session")
        self.add.clicked.connect(lambda: self.mark(slider.value()))
        self.copy = action_ui.button("Copy Cues", theme, "copy")
        self.copy.setObjectName("copyCues")
        self.copy.clicked.connect(self._copy)
        actions = QHBoxLayout()
        for button in (self.add, self.copy):
            button.setProperty("variant", "outline")
            actions.addWidget(button)
        self.rows.addLayout(actions)
        views.set_theme_style(self, Template("""
            QPushButton#jumpCue, QPushButton#removeCue {color: $text; background: $btn;
                border: 1px solid transparent; border-radius: $radius_btn; padding: 3px 6px;}
            QLineEdit {background: $bg; color: $text; border: 1px solid $line;
                border-radius: $radius_btn; padding: 3px 6px;}
            QLineEdit:focus {border-color: $ring;}
        """), theme)
        self.changed.connect(self._refresh)
        self.changed.connect(self._save)
        self._refresh()
        slider.rangeChanged.connect(self._bound)
        self._bound(slider.minimum(), slider.maximum())

    def attach(self, inspector):
        inspector.section("Cue Points", "session")
        self.header = inspector._sections[-1]
        self._refresh()
        inspector._add(self)

    def _refresh(self):
        count = len(self.points)
        self.copy.setEnabled(bool(count))
        self.copy.setToolTip(f"Copy {views.plural(count, 'cue')} as timestamped chapters")
        if self.header:
            self.header.findChild(QLabel, "inspNote").setText(f"{count} · session")
            hint = f"{views.plural(count, 'cue')} this session. Shift-click the waveform or add the current position."
            self.header.setToolTip(hint)
            self.header.setAccessibleDescription(hint)

    def _copy(self):
        lines = [f"{_stamp(pos)} {field.text().strip() or f'Cue {i}'}"
                 for i, (pos, field) in enumerate(sorted(self.points.items()), 1)]
        QApplication.clipboard().setText("\n".join(lines))
        if self.notify:
            self.notify("Cues copied")

    def _save(self):
        if self.key is None or self.pending:
            return
        _session_cues.pop(self.key, None)
        if self.points:
            _session_cues[self.key] = {pos: field.text() for pos, field in self.points.items()}
            if len(_session_cues) > 128:
                _session_cues.popitem(last=False)

    def _bound(self, low, high):
        self.add.setEnabled(high > low)
        if high <= low:
            return
        if self.pending:
            for pos, name in self.pending.items():
                if pos <= high:
                    self.mark(pos, name)
            self.pending = {}
            self._save()
        for pos in list(self.points):
            if pos > high:
                self.remove(pos)

    def mark(self, pos, name=""):
        from qv.desktop.theme import icon
        from qv.preview import action_ui

        if not self.slider.maximum():
            return
        pos = max(0, min(pos, self.slider.maximum()))
        if pos in self.points:
            self.points[pos].setFocus()
            return
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        stamp = _stamp(pos)
        jump = action_ui.FramedButton(stamp, objectName="jumpCue", accessibleName="Seek to " + stamp, radius=5)
        jump.setProperty("variant", "outline")
        jump.setToolTip("Jump to " + stamp)
        jump.clicked.connect(lambda: self.slider.setValue(pos))
        field = QLineEdit(name, objectName="cueName", accessibleName="Cue at " + stamp,
                          placeholderText="Name", maxLength=60)
        field.setMinimumWidth(0)
        field.textChanged.connect(self._save)
        remove = action_ui.FramedButton(icon("x", self.theme["text_muted"]), "",
                                        objectName="removeCue", accessibleName="Remove Cue at " + stamp, radius=5)
        remove.setProperty("variant", "ghost")
        remove.setToolTip("Remove Cue")
        remove.clicked.connect(lambda: self.remove(pos))
        layout.addWidget(jump)
        layout.addWidget(field, 1)
        if self.clip and pos < self.slider.maximum() and self.clip.button.isEnabled():
            cut = action_ui.FramedButton(icon("scissors", self.theme["text"]), "", radius=5)
            cut.setProperty("variant", "ghost")
            cut.setAccessibleName("Clip From " + stamp)
            cut.setToolTip("Select from this cue to the next cue or the end of the track")

            def select_clip():
                end = min((x for x in self.points if x > pos), default=self.slider.maximum())
                self.clip.select(pos, end)
                self.clip.button.setChecked(True)
                self.clip.shell.activate_mode("Play")

            cut.clicked.connect(select_clip)
            layout.addWidget(cut)
        layout.addWidget(remove)
        self.points[pos] = field
        self.rows.insertWidget(sorted(self.points).index(pos), row)
        self.changed.emit()

    def remove(self, pos):
        row = self.points.pop(pos).parentWidget()
        row.setParent(None)
        row.deleteLater()
        self.changed.emit()

    def draw(self, paint, area, duration, colour):
        for pos in self.points:
            if pos <= duration:
                x = area.left() + round((area.width() - 1) * pos / duration)
                paint.fillRect(x, area.top(), 1, area.height(), colour)
                paint.fillRect(x - 3, area.top(), 7, 5, colour)


class _FramePreview(QLabel):
    """Get fixed-size pixels, never encoded images, from the sandbox."""

    def __init__(self, path, cmd, parent=None):
        super().__init__(parent)
        self.cues = None
        self.cmd = cmd
        self.process = QProcess(self)
        self.process.setStandardInputFile(path)
        self.stderr = b""
        self.failure = ""
        self.process.readyReadStandardError.connect(self._read_errors)
        self.process.finished.connect(self._finished)
        self.destroyed.connect(self.process.kill)
        self.deadline = QTimer(self)
        self.deadline.setSingleShot(True)
        self.deadline.timeout.connect(self._timeout)

    def _read_errors(self):
        self.stderr = (self.stderr + bytes(self.process.readAllStandardError()))[-2048:]

    def _timeout(self):
        self.failure = "FFmpeg timed out"
        self.process.kill()

    def show_time(self, event, position):
        QToolTip.showText(event.globalPosition().toPoint(), _stamp(position), self)

    def _run(self, inputs, filters):
        self.stderr = b""
        self.failure = ""
        self.deadline.start(10000)
        self.process.start(self.cmd[0], self.cmd[1:] + inputs + ["-i", "fd:"] + filters + [
            "-frames:v", "1", "-pix_fmt", "rgba", "-f", "rawvideo", "pipe:1"])

    def _frame_at(self, position):
        w, h = self.size_px
        self._run(["-ss", str(position / 1000)], [
            "-map", "0:V:0", "-vf",
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"])

    def _finished(self, code, status):
        self.deadline.stop()
        payload = bytes(self.process.readAllStandardOutput())
        w, h = self.size_px
        if code or status != QProcess.NormalExit or len(payload) != w * h * 4:
            self._read_errors()
            reason = " ".join(self.stderr.decode("utf-8", "replace").split())[-320:]
            if not reason:
                reason = f"FFmpeg exited with code {code}" if code else (
                    "FFmpeg returned incomplete pixels" if payload else "FFmpeg returned empty output")
            self.failure = self.failure or reason
            self._receive(None)
        else:
            self._receive(QPixmap.fromImage(QImage(payload, w, h, QImage.Format_RGBA8888)))


class Analysis(_FramePreview):
    """Render only when requested, with at most one seek or spectrum in flight."""

    def __init__(self, path, cmd, slider, video, shell, columns=3, interval=0, resolve_command=None):
        super().__init__(path, cmd)
        self.slider, self.video, self.shell = slider, video, shell
        self.resolve_command = resolve_command
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.retry_button = QPushButton("Retry")
        self.retry_button.setProperty("variant", "outline")
        views.set_theme_style(self.retry_button, Template("""
            QPushButton {background: $btn; color: $text; border: 1px solid $line;
                border-radius: $radius_btn; padding: 5px 14px;}
            QPushButton:hover {background: $btn_hover;}
            QPushButton:focus {border-color: $ring;}
        """), shell.theme)
        self.retry_button.clicked.connect(self.retry)
        self.retry_button.hide()
        layout = QVBoxLayout(self)
        layout.addStretch()
        layout.addWidget(self.retry_button, 0, Qt.AlignHCenter)
        self.size_px = (320, 180) if video else (960, 400)
        self.frames = []
        self.complete = False
        self.positions = []
        self.columns, self.interval = columns, interval * 1000
        self.setAlignment(Qt.AlignCenter)
        self.setText("Waiting for duration…")
        self.setAccessibleName("Storyboard" if video else "Spectrogram")
        if not video:
            self.setFocusPolicy(Qt.StrongFocus)
            self.setMouseTracking(True)
            self.setAccessibleDescription("Click to seek. Left and Right move five seconds.")
        self.process.errorOccurred.connect(self._error)
        slider.rangeChanged.connect(self._next)

    def _error(self, error):
        if error == QProcess.FailedToStart:
            self.deadline.stop()
            self._unavailable("Could not start FFmpeg — " + self.process.errorString()[:320])

    def _unavailable(self, reason):
        self.complete = True
        self.unsetCursor()
        self.setText(f"{self.accessibleName()} unavailable\n{reason}")
        self.setToolTip(self.text())
        self.setAccessibleDescription(self.text())
        self.retry_button.show()

    def retry(self):
        if not self.complete:
            return
        if self.resolve_command:
            self.cmd = self.resolve_command()
        self.complete = False
        self.frames.clear()
        self.positions.clear()
        self.failure = ""
        self.retry_button.hide()
        self.setText("Waiting for duration…")
        self.setToolTip("")
        self.setAccessibleDescription("" if self.video else "Click to seek. Left and Right move five seconds.")
        self._next()

    def showEvent(self, event):
        super().showEvent(event)
        self._next()

    def _next(self):
        if self.complete or not self.isVisible() or self.process.state() != QProcess.NotRunning:
            return
        if not self.cmd:
            self._unavailable("FFmpeg or its sandbox (bubblewrap) is missing")
            return
        duration = self.slider.maximum()
        if not duration:
            return
        self.setText("Rendering…")
        if self.video:
            if not self.positions:
                count = self.columns ** 2
                if self.interval:
                    self.positions = list(range(0, duration, self.interval)[:count])
                else:
                    self.positions = [round(duration * (i + 0.5) / count) for i in range(count)]
                self.setToolTip("Click a frame to seek")
                self.setCursor(Qt.PointingHandCursor)
            self._frame_at(self.positions[len(self.frames)])
        else:
            # Limit showspectrumpic's whole-stream sample buffer.
            self._run([], ["-filter_complex",
                "[0:a:0]atrim=end=600,aformat=sample_rates=22050:channel_layouts=mono,"
                "showspectrumpic=s=960x400:legend=0:scale=log:fscale=log:color=intensity"])

    def _receive(self, pix):
        if pix is None and not self.frames:
            if self.video and self.positions and self.positions[0]:
                self.positions[0] = 0
                QTimer.singleShot(0, self, self._next)
            else:
                self._unavailable(self.failure or "No frame was decoded")
            return
        if not self.video:
            self.setCursor(Qt.CrossCursor)
        self.frames.append(pix)
        if pix is None:
            count = views.plural(self.frames.count(None), "frame")
            note = f"{count} unavailable — {self.failure}"
            self.setToolTip(note)
            self.setAccessibleDescription(note)
        self.complete = not self.video or len(self.frames) == len(self.positions)
        self.update()
        if not self.complete:
            QTimer.singleShot(0, self, self._next)

    def _tile(self, i):
        columns = self.columns
        rows = max(1, (len(self.positions) + columns - 1) // columns)
        return QRect(self.width() * (i % columns) // columns, self.height() * (i // columns) // rows,
                     self.width() // columns, self.height() // rows).adjusted(3, 3, -3, -3)

    def paintEvent(self, event):
        if not any(self.frames):
            return super().paintEvent(event)
        paint = QPainter(self)
        paint.setRenderHint(QPainter.SmoothPixmapTransform)
        if self.video:
            for i, pix in enumerate(self.frames):
                cell = self._tile(i)
                if not pix:
                    paint.setPen(QColor(self.shell.theme["text_faint"]))
                    paint.drawText(cell, Qt.AlignCenter, "Frame unavailable")
                    continue
                box = QRect(QPoint(), pix.size().scaled(cell.size(), Qt.KeepAspectRatio))
                box.moveCenter(cell.center())
                paint.drawPixmap(box, pix)
                secs = self.positions[i] // 1000
                label = f"{secs // 60}:{secs % 60:02d}"
                stamp = QRect(box.x(), box.y(), paint.fontMetrics().horizontalAdvance(label) + 12, 22)
                paint.fillRect(stamp, QColor(0, 0, 0, 180))
                paint.setPen(Qt.white)
                paint.drawText(stamp, Qt.AlignCenter, label)
        else:
            area = self.spectrum()
            paint.drawPixmap(area, self.frames[0])
            end = min(600000, self.slider.maximum())
            if end and self.slider.value() <= end:
                x = area.left() + round((area.width() - 1) * self.slider.value() / end)
                paint.fillRect(x, area.top(), 2, area.height(), Qt.white)
            if self.cues and end:
                self.cues.draw(paint, area, end, QColor(self.shell.theme["ring"]))
            secs = min(600, self.slider.maximum() // 1000)
            paint.setPen(QColor(self.shell.theme["text_bright"]))
            paint.drawText(self.rect(), Qt.AlignTop | Qt.AlignHCenter, "Frequency · 11 kHz")
            paint.drawText(self.rect(), Qt.AlignBottom | Qt.AlignHCenter,
                           f"0 Hz   ·   0:00 – {secs // 60}:{secs % 60:02d}   ·   Log Scale")

    def spectrum(self):
        return self.rect().adjusted(14, 25, -14, -35)

    def mouseMoveEvent(self, event):
        area = self.spectrum()
        if not self.video and any(self.frames) and area.contains(event.position().toPoint()):
            end = min(600000, self.slider.maximum())
            pos = round((event.position().x() - area.left()) * end / area.width())
            self.show_time(event, pos)
            if event.buttons() & Qt.LeftButton:
                self.slider.setValue(pos)

    def keyPressEvent(self, event):
        end = min(600000, self.slider.maximum())
        steps = {Qt.Key_Left: self.slider.value() - 5000, Qt.Key_Right: self.slider.value() + 5000,
                 Qt.Key_Home: 0, Qt.Key_End: end}
        if not self.video and any(self.frames) and event.key() in steps:
            self.slider.setValue(min(steps[event.key()], end))
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if not self.video:
            self.mouseMoveEvent(event)
            return
        if event.button() == Qt.LeftButton:
            for i, pix in enumerate(self.frames):
                if pix and self._tile(i).contains(event.position().toPoint()):
                    self.slider.setValue(self.positions[i])
                    self.shell.activate_mode("Play")
                    return


class VideoPanel(QWidget):
    """Give the seek bar its own row when frame controls would crowd it."""

    def __init__(self, controls, slider, time_label):
        super().__init__()
        self.controls = controls
        self.slider = slider
        self.time_label = time_label

    def resizeEvent(self, event):
        super().resizeEvent(event)
        inline = self.controls.indexOf(self.slider) >= 0
        if event.size().width() < 540:
            if inline:
                self.layout().insertWidget(1, self.slider)
        elif not inline:
            self.controls.insertWidget(self.controls.indexOf(self.time_label), self.slider, 1)


class ClipRange(QWidget):
    def __init__(self, window, path, cmd, slider, controls, layout, play):
        super().__init__()
        theme = window.theme
        views.set_theme_style(self, Template("""
            QTimeEdit {background: $btn; color: $text; border: 1px solid $line;
                border-radius: $radius_btn; padding: 4px;}
            QTimeEdit:focus {border-color: $ring;}
        """), theme)
        self.shell = window._shell
        button = self.button = QPushButton("Clip", objectName="openBtn")
        button.setProperty("variant", "outline")
        button.setCheckable(True)
        button.setToolTip("Drag on the waveform or enter start and end times")
        controls.insertWidget(4, button)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 0, 8, 0)
        row.addStretch()
        self.start, self.end = QTimeEdit(), QTimeEdit()
        for field, name in ((self.start, "Start"), (self.end, "End")):
            field.setAccessibleName(name)
            field.setDisplayFormat("mm:ss.zzz")
            field.setButtonSymbols(QTimeEdit.NoButtons)
            field.timeChanged.connect(self.refresh)
            row.addWidget(field)
            if field is self.start:
                row.addWidget(QLabel("–"))
        self.play = QPushButton("Play Clip", objectName="openBtn")
        self.save = QPushButton("Save Clip", objectName="openBtn")
        for action in (self.play, self.save):
            action.setProperty("variant", "outline")
            row.addWidget(action)
        row.addStretch()
        self.hide()
        layout.insertWidget(layout.count() - 1, self)

        def duration(_, ms):
            button.setEnabled(0 < ms < 86400000)
            if not button.isEnabled():
                button.setChecked(False)
                return
            for field in (self.start, self.end):
                field.setDisplayFormat("hh:mm:ss.zzz" if ms >= 3600000 else "mm:ss.zzz")
                field.setMaximumTime(QTime.fromMSecsSinceStartOfDay(ms))
            self.select(0, ms)

        def save():
            start, end = self.bounds()
            if end > start:
                track = window._shell.findChild(QComboBox, "audioTrack")
                stream = track.currentIndex() if track else 0
                _export(window, path, cmd, "Save Clip", "wav", [
                    "-map", f"0:a:{stream}", "-t", str((end-start)/1000),
                    "-c:a", "pcm_s16le", "-f", "wav"], start)

        duration(0, slider.maximum())
        slider.rangeChanged.connect(duration)
        button.toggled.connect(self.setVisible)
        self.play.clicked.connect(lambda: play(*self.bounds()))
        self.save.clicked.connect(save)

    def bounds(self):
        return self.start.time().msecsSinceStartOfDay(), self.end.time().msecsSinceStartOfDay()

    def select(self, a, b):
        self.start.setTime(QTime.fromMSecsSinceStartOfDay(min(a, b)))
        self.end.setTime(QTime.fromMSecsSinceStartOfDay(max(a, b)))

    def refresh(self):
        start, end = self.bounds()
        self.play.setEnabled(end > start)
        self.save.setEnabled(end > start)


class Timeline(_FramePreview):
    """A seekable audio waveform or the video frame under the pointer."""

    def __init__(self, path, slider, layout, video, theme, cmd):
        super().__init__(path, cmd, layout.parentWidget())
        self.hide()
        self.slider = slider
        self.video = video
        self.theme = theme
        self.clip = self.anchor = None
        if video:
            self.size_px = (192, 108)
            self.setObjectName("thumbnail")
            self.setFixedSize(194, 110)
            views.set_theme_style(self, Template("border: 1px solid $border; background: $bg;"), theme)
            self.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.request = None
            self.timer = QTimer(self)
            self.timer.setSingleShot(True)
            self.timer.timeout.connect(self._thumbnail)
            slider.setMouseTracking(True)
            slider.installEventFilter(self)
        else:
            self.size_px = (1024, 60)
            self.setObjectName("waveform")
            self.setAccessibleName("Seek")
            self.setFocusPolicy(Qt.TabFocus)
            self.setFixedHeight(48)
            self.setCursor(Qt.PointingHandCursor)
            self.setMouseTracking(True)
            self.setAccessibleDescription("Click or drag to seek")
            layout.insertWidget(layout.count() - 1, self)
            slider.rangeChanged.connect(self._waveform)

    def _waveform(self, start, end):
        # Bound the sample buffer used by showwavespic for long recordings.
        if 0 < end <= 3600000 and self.process.state() == QProcess.NotRunning:
            self._run([], ["-filter_complex",
                "[0:a:0]aformat=sample_rates=4000:channel_layouts=mono,atrim=end=3600,"
                "showwavespic=s=1024x60:colors=white:scale=sqrt:draw=full"])

    def _thumbnail(self):
        if self.request is None or self.process.state() != QProcess.NotRunning:
            return
        position = self.request
        self.request = None
        self._frame_at(position)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Leave:
            self.timer.stop()
            self.request = None
            self.hide()
        elif event.type() == QEvent.MouseMove and obj.maximum():
            x = int(event.position().x())
            target = obj.mapTo(self.parentWidget(), QPoint(x, 0))
            self.move(max(0, min(self.parentWidget().width() - self.width(),
                                 target.x() - self.width() // 2)),
                      max(0, target.y() - self.height() - 10))
            self.request = min(obj._value_at(x), max(0, obj.maximum() - 100))
            if not self.timer.isActive():
                self.timer.start(120)
        return False

    def _receive(self, pix):
        if self.video:
            if self.request is not None:
                self.timer.start(1)
            if not self.slider.underMouse():
                return
        if pix is None:
            return
        if self.video:
            self.setPixmap(pix)
            self.raise_()
        else:
            self.wave = fill_height(pix)
            self.slider.hide()
        self.show()

    def paintEvent(self, event):
        if self.video:
            super().paintEvent(event)
            return
        paint = QPainter(self)
        area = self.rect().adjusted(14, 0, -14, 0)
        x = round(area.width() * self.slider.value() / max(1, self.slider.maximum()))
        pix = self.wave.copy()
        tint = QPainter(pix)
        tint.setCompositionMode(QPainter.CompositionMode_SourceIn)
        tint.fillRect(pix.rect(), QColor(self.theme["text_muted"]))
        tint.fillRect(0, 0, round(x * pix.width() / max(1, area.width())), pix.height(),
                      QColor(self.theme["accent"]))
        tint.end()
        paint.setRenderHint(QPainter.SmoothPixmapTransform)
        paint.drawPixmap(area, pix)
        if self.clip and self.clip.isVisible() and self.slider.maximum():
            a, b = [area.left() + round((area.width()-1)*ms/self.slider.maximum())
                    for ms in self.clip.bounds()]
            ink = QColor(self.theme["accent"])
            paint.fillRect(a, 0, 2, area.height(), ink)
            paint.fillRect(b, 0, 2, area.height(), ink)
            ink.setAlpha(65)
            paint.fillRect(a, 0, b-a, area.height(), ink)
        if self.cues and self.slider.maximum():
            self.cues.draw(paint, area, self.slider.maximum(), QColor(self.theme["ring"]))
        paint.setPen(QColor(self.theme["text_bright"]))
        paint.drawLine(area.left() + x, 0, area.left() + x, area.height())

    def position_at(self, event):
        fraction = (event.position().x() - 14) / max(self.width() - 28, 1)
        return round(max(0, min(1, fraction)) * self.slider.maximum())

    def mousePressEvent(self, event):
        if not self.video and event.button() == Qt.LeftButton:
            if self.cues and event.modifiers() & Qt.ShiftModifier:
                self.cues.mark(self.position_at(event))
                return
            if self.clip and self.clip.isVisible():
                self.anchor = self.position_at(event)
                self.clip.select(self.anchor, self.anchor)
                return
            self.slider.setSliderDown(True)
            self.slider.setValue(self.position_at(event))

    def mouseMoveEvent(self, event):
        if not self.video:
            pos = self.position_at(event)
            self.show_time(event, pos)
            if self.anchor is not None:
                self.clip.select(self.anchor, pos)
            elif self.slider.isSliderDown():
                self.slider.setValue(pos)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self.anchor is not None:
                self.clip.select(self.anchor, self.position_at(event))
                self.anchor = None
            self.slider.setSliderDown(False)

    def keyPressEvent(self, event):
        targets = {Qt.Key_Home: 0, Qt.Key_End: self.slider.maximum(),
                   Qt.Key_PageUp: self.slider.value() + 5000,
                   Qt.Key_PageDown: self.slider.value() - 5000}
        if event.key() in targets:
            self.slider.setValue(targets[event.key()])
        else:
            super().keyPressEvent(event)


TAGS = {
    "title": "Title", "artist": "Artist", "album": "Album", "album_artist": "Album Artist",
    "track": "Track", "disc": "Disc", "date": "Date", "genre": "Genre", "composer": "Composer",
    "publisher": "Publisher", "bpm": "BPM", "comment": "Comment",
}
MUXERS = {"mp3": "mp3", "flac": "flac", "m4a": "ipod", "m4b": "ipod",
          "mka": "matroska", "ogg": "ogg", "opus": "ogg", "wav": "wav"}
AUDIO_CODECS = {"FLAC": "flac", "MP3": "libmp3lame", "WAV": "pcm_s16le",
                "M4A": "aac", "Opus": "libopus"}


def edit_tags(window, info):
    from qv.preview.views import ThemedDialog

    dialog = ThemedDialog(window, "Edit Tags")
    form = QFormLayout(dialog)
    form.addRow(QLabel("Save your changes to a new copy."))
    fields = {}
    for key, label in TAGS.items():
        fields[key] = QLineEdit(info.get(key) or "")
        form.addRow(label, fields[key])
    buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    dialog.resize(420, dialog.sizeHint().height())
    accepted = dialog.exec()
    # Unchanged fields may have been shortened by the probe. Preserve them.
    changes = {key: field.text() for key, field in fields.items() if field.isModified()}
    dialog.deleteLater()
    return changes if accepted else {}


def _export(window, source, cmd, title, ext, options, start=None, *, artwork=None):
    """Stream to an unpublished file. Never give the decoder a host pathname."""
    folder = Path(window.archive_origin(source)).parent
    name = Path(source).stem + "-" + title.lower().replace(" ", "-") + "." + ext
    chosen, _ = QFileDialog.getSaveFileName(
        window, title, str(folder / name), f"{ext.upper()} (*.{ext})",
        options=QFileDialog.DontConfirmOverwrite)
    if not chosen:
        return
    target = Path(chosen)
    if target.suffix.lower() != "." + ext:
        target = Path(str(target) + "." + ext)
    if os.path.lexists(target):
        window.notify("Choose a new filename to keep the existing file.", "followup")
        return
    try:
        tmp = tempfile.TemporaryDirectory(dir=target.parent, prefix=".quickview-")
    except OSError:
        window.notify("Cannot create a copy in this folder.", "failure")
        return
    if artwork is not None:
        # Bind a private snapshot, never a live host path or an image sequence.
        cover = Path(tmp.name) / "cover"
        try:
            cover.write_bytes(artwork)
        except OSError:
            tmp.cleanup()
            window.notify("Cannot stage this artwork.", "failure")
            return
        boundary = cmd.index("--")
        cmd = cmd[:boundary] + ["--ro-bind", str(cover), "/cover"] + cmd[boundary:]
    output = Path(tmp.name) / "output"
    progress = QProgressDialog(f"{title}…", "Cancel", 0, 0, window)
    progress.setWindowTitle(title)
    progress.setWindowModality(Qt.WindowModal)
    process = QProcess(progress)
    process.setStandardInputFile(source)
    process.setStandardOutputFile(str(output))
    process.setStandardErrorFile(QProcess.nullDevice())
    progress.canceled.connect(process.kill)
    progress.destroyed.connect(process.kill)

    def done(code, status):
        from shiboken6 import isValid
        if not isValid(progress) or not isValid(window):
            tmp.cleanup()
            return
        canceled = progress.wasCanceled()
        progress.reset()
        progress.deleteLater()
        try:
            if canceled:
                return
            if code or status != QProcess.NormalExit or not output.stat().st_size:
                window.notify("FFmpeg could not export this format or position.", "failure")
                return
            # An existing file, even one created during the export, wins.
            os.link(output, target)
            if window.current_path == source:
                window.notify("Copy saved")
        except OSError:
            window.notify("Cannot save this copy. Try another name or folder.", "failure")
        finally:
            tmp.cleanup()

    process.finished.connect(done)
    process.errorOccurred.connect(
        lambda err: done(1, QProcess.CrashExit) if err == QProcess.FailedToStart else None)
    seek = ["-ss", str(start / 1000)] if start is not None else []
    progress.show()
    process.start(cmd[0], cmd[1:] + seek + ["-i", "fd:"] + options + ["-fd", "1", "fd:"])


def actions(window, path):
    controls = getattr(window, "_media_controls", None)
    if not controls or path != window.current_path or window.current_kind not in ("audio", "video"):
        return []
    info = controls.get("info") or {}
    streams = info.get("streams") or []
    state = controls["state"]
    cmd = controls.get("command")
    video = window.current_kind == "video"

    def timestamp():
        seconds, ms = divmod(state["position"], 1000)
        hours, rest = divmod(seconds, 3600)
        minutes, seconds = divmod(rest, 60)
        window._copy_text(f"{hours:02d}:{minutes:02d}:{seconds:02d}.{ms:03d}", "Timestamp copied")

    def start():
        return min(state["position"], max(0, state["duration"] - 100))

    def gif():
        position = start()
        duration, ok = QInputDialog.getInt(window, "Create GIF", "Seconds From Here", 3, 1, 15)
        if ok:
            _export(window, path, cmd, "Create GIF", "gif", [
                "-map", "0:V:0", "-t", str(duration), "-vf", "fps=12,scale='min(640,iw)':-1",
                "-f", "gif"], position)

    def convert(extract=False):
        title = "Extract Audio" if extract else "Convert"
        audio = extract or not video
        formats = list(AUDIO_CODECS) if audio else ["MP4", "WebM"]
        fmt, ok = QInputDialog.getItem(window, title, "Format", formats, 0, False)
        if not ok:
            return
        ext = fmt.lower()
        if audio:
            options = ["-map", "0:a:0", "-c:a", AUDIO_CODECS[fmt], "-f", MUXERS[ext]]
        else:
            options = ["-map", "0:V:0", "-map", "0:a:0?", "-pix_fmt", "yuv420p"]
            if fmt == "MP4":
                options += ["-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac"]
            else:
                options += ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "6",
                            "-c:a", "libopus"]
            options += ["-f", ext]
        _export(window, path, cmd, title, ext, options)

    def retag():
        tags = edit_tags(window, info)
        if tags:
            options = ["-map", "0", "-c", "copy"]
            for key, value in tags.items():
                options += ["-metadata:s:a:0" if MUXERS[ext] == "ogg" else "-metadata", f"{key}={value}"]
            _export(window, path, cmd, "Edit Tags", ext, options + ["-f", MUXERS[ext]])

    result = [("Copy Timestamp", timestamp)]
    text = "\n".join(f"{label}: {info[key]}" for key, label in TAGS.items() if info.get(key))
    if text:
        result.append(("Copy Tags", lambda: window._copy_text(text, "Tags copied")))
    if not cmd:
        return result
    png = ["-frames:v", "1", "-c:v", "png", "-f", "image2pipe"]
    covers = [s["index"] for s in streams if s.get("attached_pic") and type(s.get("index")) is int and 0 <= s["index"] < 64]
    if covers:
        def save_artwork():
            selected = controls.get("art_stream")
            art = selected if selected in covers else covers[0]
            _export(window, path, cmd, "Save Artwork", "png", ["-map", f"0:{art}"] + png)
        result.append(("Save Artwork", save_artwork))
    if video and Path(path).suffix.lower() == ".mp4" and sum(
        s.get("type") == "video" and not s.get("attached_pic") for s in streams
    ) == 1 and len(covers) == 1:
        result.append(("Replace Artwork", lambda: _video_artwork(window, path, cmd, covers[0], True)))
        result.append(("Remove Artwork", lambda: _video_artwork(window, path, cmd, covers[0], False)))
    if video:
        result += [("Save Frame", lambda: _export(window, path, cmd, "Save Frame", "png",
                                                  ["-map", "0:V:0"] + png, start())),
                   ("Create GIF", gif)]
        if not streams or any(s.get("type") == "audio" for s in streams):
            result.append(("Extract Audio", lambda: convert(extract=True)))
    else:
        ext = Path(path).suffix[1:].lower()
        if ext in MUXERS:
            result.append(("Edit Tags", retag))
    result.append(("Convert", convert))
    return result

def _video_artwork(window, path, cmd, stream, replace):
    import stat

    title = "Replace Artwork" if replace else "Remove Artwork"
    options = ["-map", "0", "-map", f"-0:{stream}", "-c", "copy"]
    data = None
    if replace:
        name, _ = QFileDialog.getOpenFileName(window, title, "", "Images (*.png *.jpg *.jpeg)")
        if not name:
            return
        try:
            with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
                info = os.fstat(source.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > 16 << 20:
                    raise ValueError
                data = source.read((16 << 20) + 1)
            if len(data) > 16 << 20 or not data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
                raise ValueError
        except (OSError, ValueError):
            window.notify("Choose a PNG or JPEG up to 16 MiB.", "failure")
            return
        codec = "png" if data.startswith(b"\x89") else "mjpeg"
        options = ["-protocol_whitelist", "file", "-f", "image2pipe", "-c:v", codec, "-i", "/cover"] + options
        options.extend(["-map", "1:v:0", "-disposition:v:1", "attached_pic"])
    _export(window, path, cmd, title, "mp4", options + ["-f", "mp4"], artwork=data)
