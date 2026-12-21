"""Audio study using QuickView's album, waveform, cue and spectrum controls."""

import math
import shutil
import subprocess

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qv.desktop import theme
from qv.media import tools
from qv.preview.controls import SeekSlider

TRACK = "Afterglow.flac"
MODES = ("Play", "Streams", "Spectrogram")


def sleeve(art):
    cover = QPixmap(str(art)).copy(100, 0, 600, 600)
    with QPainter(cover) as painter:
        painter.setPen(Qt.white)
        font = painter.font()
        font.setPixelSize(36)
        font.setBold(True)
        font.setLetterSpacing(font.SpacingType.AbsoluteSpacing, 6)
        painter.setFont(font)
        painter.drawText(30, 63, "AFTERGLOW")
        font.setPixelSize(15)
        painter.setFont(font)
        painter.drawText(33, 94, "FIELDWORK")
    return cover


def make_track(folder, art):
    """Loop the locally generated settings sample and embed the same sleeve."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return
    image = folder.parent / "Sleeve.png"
    if not sleeve(art).save(str(image)):
        return
    target = folder / TRACK
    try:
        subprocess.run(
            [
                ffmpeg,
                "-nostdin",
                "-v",
                "error",
                "-stream_loop",
                "15",
                "-i",
                str(folder / "Dawn.wav"),
                "-i",
                str(image),
                "-map",
                "0:a",
                "-map",
                "1:v",
                "-c:a",
                "flac",
                "-c:v",
                "copy",
                "-disposition:v",
                "attached_pic",
                "-metadata",
                "title=Afterglow",
                "-metadata",
                "artist=Fieldwork",
                "-metadata",
                "album=Blue Hour",
                "-metadata",
                "track=3",
                "-metadata",
                "genre=Ambient",
                str(target),
            ],
            check=True,
            timeout=8,
        )
    except (OSError, subprocess.SubprocessError):
        target.unlink(missing_ok=True)
    finally:
        image.unlink(missing_ok=True)


def frames():
    # Illustrate the four notes of Dawn.wav. Live Preview analyses the encoded file.
    wave, spectrum = QPixmap(1024, 60), QPixmap(960, 400)
    wave.fill(Qt.transparent)
    spectrum.fill(QColor("#170b2e"))
    with QPainter(wave) as w, QPainter(spectrum) as s:
        for x in range(1024):
            level = math.sin(math.pi * (x % 16) / 16)
            h = round(29 * math.sqrt(level))
            w.fillRect(x, 30 - h, 1, 2 * h, Qt.white)
            y = (284, 256, 236, 201)[x // 16 % 4]
            for spread, colour in (
                (55, "#3b175b"),
                (21, "#942569"),
                (9, "#ee6060"),
                (3, "#ffcd65"),
            ):
                s.setOpacity(level)
                s.fillRect(
                    int(x * 960 / 1024), y - spread, 1, 2 * spread, QColor(colour)
                )
    return wave, spectrum


def audio(screen, art):
    screen.bar.set_stats(
        [("Duration", "0:32"), ("Format", "FLAC"), ("Channels", "Mono")]
    )
    stack = QStackedWidget()
    screen.main.setContentsMargins(0, 0, 0, 0)
    screen.main.addWidget(stack)
    body = QWidget()
    layout = QVBoxLayout(body)
    layout.setContentsMargins(0, 0, 0, 8)
    stack.addWidget(body)
    cover, _, title, subtitle = tools.audio_cover(sleeve(art), 0, screen.theme)
    title.setText("Afterglow")
    subtitle.setText("Fieldwork  ·  Blue Hour")
    layout.addWidget(cover, 1)
    controls = QHBoxLayout()
    controls.setContentsMargins(14, 0, 14, 0)
    layout.addLayout(controls)
    slider = SeekSlider(Qt.Horizontal, accessibleName="Seek")
    slider.setRange(0, 32000)
    slider.setValue(7800)

    def button(name, icon):
        b = QPushButton(
            checkable=True, accessibleName=name, toolTip=name, objectName="tocBtn"
        )
        b.setIcon(theme.icon(icon, screen.theme["text_bright"]))
        b.setFixedSize(36, 28)
        controls.addWidget(b)
        return b

    play = button("Play", "play")
    controls.addWidget(slider)
    clock = QLabel()
    controls.addWidget(clock)
    controls.addStretch()
    repeat = button("Loop", "repeat")
    speed = QComboBox(accessibleName="Playback Speed")
    speed.addItems(["0.5×", "0.75×", "1×", "1.25×", "1.5×", "2×"])
    speed.setCurrentText("1×")
    controls.addWidget(speed)
    mute = button("Mute", "volume-2")
    mute.toggled.connect(
        lambda on: mute.setIcon(
            theme.icon("volume-x" if on else "volume-2", screen.theme["text_bright"])
        )
    )
    wave, spectrum = frames()
    timeline = tools.Timeline("", slider, layout, False, screen.theme, [])
    timeline._receive(wave)
    tree = QTreeWidget()
    tree.setHeaderLabels(["#", "Codec", "Channels", "Sample Rate"])
    tree.addTopLevelItem(QTreeWidgetItem(["1", "FLAC", "Mono", "16 kHz"]))
    tree.setRootIsDecorated(False)
    stack.addWidget(tree)
    graph = tools.Analysis("", [], slider, False, screen)
    graph._receive(spectrum)
    stack.addWidget(graph)
    screen.mode_changed.connect(lambda mode: stack.setCurrentIndex(MODES.index(mode)))
    screen.side.section("Metadata")
    for key, val in (
        ("Title", "Afterglow"),
        ("Artist", "Fieldwork"),
        ("Album", "Blue Hour"),
        ("Track", 3),
        ("Genre", "Ambient"),
    ):
        screen.side.kv(key, val)
    if screen.proposed:
        marks = tools.CuePoints(slider, screen.theme)
        marks.attach(screen.side)
        for view in (timeline, graph):
            view.cues = marks
            marks.changed.connect(view.update)
        marks.mark(4000, "Intro")
        marks.mark(22000, "Reprise")
    screen.side.section("Audio")
    screen.side.kv("Codec", "FLAC")
    screen.side.kv("Channels", "Mono")
    screen.side.kv("Sample Rate", "16 kHz")
    screen.side.section("Container")
    screen.side.kv("Duration", "0:32")
    screen.side.kv("Cover Art", "PNG")
    timer = QTimer(screen, interval=80)

    def tick():
        if slider.isSliderDown():
            return
        pos = slider.value() + round(timer.interval() * float(speed.currentText()[:-1]))
        if pos >= slider.maximum():
            if repeat.isChecked():
                pos = 0
            else:
                play.setChecked(False)
        slider.setValue(pos)

    def playing(on):
        if on and slider.value() == slider.maximum():
            slider.setValue(0)
        play.setAccessibleName("Pause" if on else "Play")
        play.setToolTip(play.accessibleName())
        play.setIcon(theme.icon("pause" if on else "play", screen.theme["text_bright"]))
        timer.start() if on else timer.stop()

    def update(pos):
        clock.setText(f"0:{pos // 1000:02d} / 0:32")
        timeline.update()
        graph.update()

    timer.timeout.connect(tick)
    play.toggled.connect(playing)
    slider.valueChanged.connect(update)
    update(slider.value())
    screen.activate_mode(screen.study if screen.study in MODES else "Play")
    screen.mode_changed.connect(
        lambda mode: screen.lab.study.setCurrentRow(MODES.index(mode))
    )
