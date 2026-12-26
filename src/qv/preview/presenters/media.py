# QuickView — a Quick Look style file previewer for KDE Plasma.
# Copyright (C) 2026 Mustapha Alioglou
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the
# Free Software Foundation, either version 3 of the License, or (at your
# option) any later version. This program is distributed WITHOUT ANY
# WARRANTY; see the LICENSE file, or <https://www.gnu.org/licenses/>.
"""Audio and video controls, stream details and metadata."""

import html
import json
import logging
import os
from string import Template

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QFont, QImage, QPixmap, QColor
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QHeaderView, QLabel, QMenu, QPushButton, QSizePolicy,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QStackedWidget,
)

from qv.desktop import theme
from qv.media import inspector as media_inspector
from qv.media import tools as media_tools
from qv.preview import views
from qv.preview.controls import SeekSlider

log = logging.getLogger("quickview")


def show_media(host, path: str, video: bool, session_factory, find_bwrap, sandbox_flags, playback_rates,
               button_width, button_height):
    autoplay = host._preview_settings.get("media_autoplay", "on") == "on"
    loop = host._preview_settings.get("media_loop") == "on"
    controls = QHBoxLayout()
    controls.setContentsMargins(14, 0, 14, 0)
    slider = SeekSlider(Qt.Horizontal)
    slider.setRange(0, 0)
    time_lbl = QLabel("0:00 / 0:00")
    wrap = media_tools.VideoPanel(controls, slider, time_lbl) if video else QWidget()
    lay = QVBoxLayout(wrap)
    lay.setContentsMargins(0, 0, 0, 8)
    lay.setSpacing(6)

    avail = host.screen_avail()
    if video:
        surface = QLabel()
        surface.setAlignment(Qt.AlignCenter)
        views.set_theme_style(surface, Template("background: $bg;"), host.theme)
        surface.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        captions = QVBoxLayout(surface)
        captions.addStretch()
        subtitle = QLabel()
        subtitle.setObjectName("subtitle")
        subtitle.setTextFormat(Qt.PlainText)
        subtitle.setAlignment(Qt.AlignCenter)
        subtitle.setWordWrap(True)
        views.set_theme_style(subtitle, Template(media_tools.subtitle_style(
            host._preview_settings["subtitle_size"], host._preview_settings["subtitle_colour"],
            host._preview_settings["subtitle_opacity"])), host.theme)
        subtitle.hide()
        captions.addWidget(subtitle)
        lay.addWidget(surface, 1)
        max_w = int(avail.width() * 0.6)
        max_h = int(avail.height() * 0.65)
    else:
        surface = None
        audio_box, art, audio_title, audio_sub = media_tools.audio_cover(
            theme.icon("music", host.theme["ring"]).pixmap(96, 96), host._preview_settings["artwork_blur"], host.theme)
        art.setVisible(host._preview_settings.get("media_artwork", "on") == "on")
        audio_title.setText(os.path.basename(path))
        abox = audio_box.layout()
        lay.addWidget(audio_box, 1)
        # Audio still needs a frame budget for cover art the decoder may
        # emit; keep it small.
        max_w, max_h = 640, 640

    def set_icon(button, label, name):
        button.setIcon(theme.icon(name, host.theme["text_bright"]))
        button.setToolTip(label)
        button.setAccessibleName(label)

    play_btn, loop_btn, mute_btn = QPushButton(), QPushButton(), QPushButton()
    for button in (play_btn, loop_btn, mute_btn):
        button.setObjectName("tocBtn")
        button.setProperty("variant", "ghost")
        button.setFlat(True)
        button.setFixedSize(36, button_height)
        button.setIconSize(QSize(18, 18))
    loop_btn.setCheckable(True)
    loop_btn.setChecked(loop)
    set_icon(loop_btn, "Loop", "repeat")

    def show_play_state(playing):
        if playing:
            set_icon(play_btn, "Pause", "pause")
        else:
            set_icon(play_btn, "Play", "play")

    def show_mute_state(muted):
        if muted:
            set_icon(mute_btn, "Unmute", "volume-x")
        else:
            set_icon(mute_btn, "Mute", "volume-2")

    show_play_state(autoplay)
    show_mute_state(False)
    speed_btn = QPushButton("1×")
    speed_btn.setObjectName("openBtn")
    speed_btn.setProperty("variant", "outline")
    speed_btn.setToolTip("Playback Speed")
    speed_btn.setFixedSize(button_width, button_height)
    speed_menu = QMenu(speed_btn)
    speed_btn.setMenu(speed_menu)
    controls.addWidget(play_btn)
    controls.addWidget(slider, 1)
    controls.addWidget(time_lbl)
    controls.addStretch(0)
    controls.addWidget(loop_btn)
    controls.addWidget(speed_btn)
    controls.addWidget(mute_btn)
    lay.addLayout(controls)
    slider.setAccessibleName("Seek")

    def resolve_command():
        return media_tools.command(find_bwrap(), sandbox_flags)

    command = resolve_command()
    timeline_enabled = host._preview_settings["video_thumbnails" if video else "audio_waveform"] == "on"
    timeline = (media_tools.Timeline(path, slider, lay, video, host.theme, command)
                if command and timeline_enabled else None)

    # Playing and the track list share the frame: a stack rather than
    # swapping widgets, so playback carries on behind the list.
    stack = QStackedWidget()
    stack.addWidget(wrap)
    tracks = QLabel("Reading streams…")
    tracks.setAlignment(Qt.AlignCenter)
    stack.addWidget(tracks)
    modes = ("Play", "Streams")
    if host._preview_settings.get("enhanced_previews", "on") == "on":
        modes += ("Storyboard" if video else "Spectrogram",)
    insights = host._preview_settings.get("enhanced_previews") == "on" and host._preview_settings.get("media_insights", "on") == "on"
    cue_mode = "Transcript" if video else "Lyrics"
    if insights:
        modes += (cue_mode,)
    shell = host._make_shell(host._file_icon(path), modes, "Play")
    analysis = None
    if "Storyboard" in modes or "Spectrogram" in modes:
        analysis = media_tools.Analysis(path, command, slider, video, shell,
                                        host._preview_settings["storyboard_columns"],
                                        host._preview_settings["storyboard_interval"], resolve_command)
        stack.addWidget(analysis)
    if insights and not video:
        shell.audio_cues = media_tools.CuePoints(slider, host.theme, path=path, notify=host.notify)
        shell.audio_cues.attach(shell.inspector)
        for view in (timeline, analysis):
            if view:
                view.cues = shell.audio_cues
                shell.audio_cues.changed.connect(view.update)
    if insights:
        shell.cues = media_inspector.Cues(host)
        shell.set_mode_visible(cue_mode, False)
        stack.addWidget(shell.cues)
    shell.set_body(stack)
    shell.mode_changed.connect(lambda m: stack.setCurrentIndex(modes.index(m)))
    host._media_stack = stack
    try:
        size = views.human_size(os.path.getsize(path))
    except OSError:
        size = None
    shell.bar.set_stats([("Size", size)])
    if not video:
        host.set_panel_size(1060, 720)

    def fmt(ms):
        s = max(int(ms), 0) // 1000
        return f"{s // 60}:{s % 60:02d}"

    def fit_time_lbl():
        # The readout follows the handle during a drag, so a clip
        # crossing 9:59 into 10:00 would widen the label, shrink the
        # slider next to it and move the value out from under the
        # cursor. Widened once per duration instead — the position
        # never formats longer than the duration does — which happens
        # before playback starts and never mid-drag. Measured after
        # the panel stylesheet is on, unlike the buttons above.
        longest = f"{fmt(state['duration'])} / {fmt(state['duration'])}"
        time_lbl.setFixedWidth(
            time_lbl.fontMetrics().horizontalAdvance(longest) + 4
        )

    state = {"duration": 0, "playing": autoplay, "rate": 1.0,
             "muted": False, "loop": loop, "position": 0}
    fit_time_lbl()

    def on_frame(img: QImage):
        if surface is None:
            if not img.isNull():
                art.setPixmap(QPixmap.fromImage(img))
            return
        pix = QPixmap.fromImage(img)
        if pix.width() > surface.width() or pix.height() > surface.height():
            pix = pix.scaled(
                surface.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        surface.setPixmap(pix)

    def on_meta(msg):
        state["duration"] = msg.get("duration", 0)
        slider.setRange(0, state["duration"])
        fit_time_lbl()
        time_lbl.setText(f"{fmt(slider.value())} / {fmt(state['duration'])}")

    def on_subtitle(msg):
        if video:
            text = str(msg.get("text", ""))[:2048]
            subtitle.setText(text)
            subtitle.setVisible(bool(text))

    clip_end = None

    def on_position(msg):
        nonlocal clip_end
        p = msg.get("position", 0)
        if clip_end is not None and p >= clip_end:
            p = clip_end
            clip_end = None
            host.media.send({"t": "pause"})
            state["playing"] = False
            show_play_state(False)
        if slider.isSliderDown():
            # Mid-drag: the player is still reporting where it was, and
            # writing that back would drag the handle out from under the
            # cursor until the seek lands. The readout still follows the
            # handle, so the drag shows where it is going to land.
            p = slider.value()
        else:
            slider.blockSignals(True)
            slider.setValue(p)
            slider.blockSignals(False)
        state["position"] = p
        if insights:
            shell.cues.sync(p)
        time_lbl.setText(f"{fmt(p)} / {fmt(state['duration'])}")
        if timeline is not None and not video:
            timeline.update()
        if analysis is not None and not video:
            analysis.update()

    def on_eof(_msg=None):
        nonlocal clip_end
        if clip_end is not None:
            clip_end = None
        elif state["loop"]:
            host.media.send({"t": "seek", "position": 0})
            host.media.send({"t": "play"})
            state["playing"] = True
            show_play_state(True)
            return
        state["playing"] = False
        show_play_state(False)

    def on_error(msg):
        error = msg if isinstance(msg, str) else msg.get("error", "failed")
        log.warning("media playback failed: %s (%s)", path, error[:500])
        if host.current_path != path:
            return
        host.clear_content()
        host.show_fallback(path, host.mime_db.mimeTypeForFile(path).name())

    host.media = session_factory(
        host, path, max_w, max_h,
        {
            "frame": on_frame, "meta": on_meta, "position": on_position,
            "eof": on_eof, "error": on_error, "subtitle": on_subtitle,
        },
    )

    def toggle():
        nonlocal clip_end
        clip_end = None
        state["playing"] = not state["playing"]
        host.media.send({"t": "play" if state["playing"] else "pause"})
        show_play_state(state["playing"])

    def set_rate(rate: float):
        state["rate"] = rate
        # %g so 1.0 reads as "1×" and 1.25 keeps its decimals.
        speed_btn.setText(f"{rate:g}×")
        for act in speed_menu.actions():
            act.setChecked(act.data() == rate)
        host.media.send({"t": "rate", "rate": rate})

    for rate in playback_rates:
        action = speed_menu.addAction(f"{rate:g}×")
        action.setCheckable(True)
        action.setChecked(rate == 1.0)
        action.setData(rate)
        action.triggered.connect(
            lambda _checked=False, r=rate: set_rate(r)
        )

    def toggle_mute():
        state["muted"] = not state["muted"]
        show_mute_state(state["muted"])
        host.media.send({"t": "mute", "muted": state["muted"]})

    def toggle_loop():
        state["loop"] = not state["loop"]
        loop_btn.setChecked(state["loop"])

    play_btn.clicked.connect(toggle)
    loop_btn.clicked.connect(lambda: toggle_loop())
    mute_btn.clicked.connect(toggle_mute)

    def seek(p):
        nonlocal clip_end
        clip_end = None
        on_position({"position": p})
        host.media.send({"t": "seek", "position": p})

    def play_clip(start, end):
        nonlocal clip_end
        seek(start)
        clip_end = end
        host.media.send({"t": "play"})
        state["playing"] = True
        show_play_state(True)

    if command and not video:
        clip = media_tools.ClipRange(host, path, command, slider, controls, lay, play_clip)
        if hasattr(shell, "audio_cues"):
            shell.audio_cues.clip = clip
        if timeline:
            timeline.clip = clip
            for field in (clip.start, clip.end):
                field.timeChanged.connect(lambda: timeline.update())

    slider.valueChanged.connect(seek)
    host._media_controls = {
        "toggle": toggle, "toggle_mute": toggle_mute,
        "toggle_loop": toggle_loop, "set_rate": set_rate,
        "state": state, "info": None, "command": command,
        "buttons": controls, "icon": set_icon, "seek": seek, "subtitle": subtitle if video else None,
        "art_layout": abox if not video else None, "art": art if not video else None,
        "set_audio_labels": (
            None if video else (audio_title, audio_sub)),
    }
    host._probe_media(path, shell, stack)


def _language(host, code):
    if not code:
        return ""
    code = str(code)
    if code in host.LANGUAGE_NAMES:
        return host.LANGUAGE_NAMES[code]
    from PySide6.QtCore import QLocale
    try:
        lang = QLocale.codeToLanguage(code, QLocale.LanguageCodeType.ISO639)
        if lang != QLocale.Language.AnyLanguage:
            return QLocale.languageToString(lang)
    except (AttributeError, TypeError):
        pass
    return code


def _short_codec(name):
    name = str(name or "")
    return name.split(" / ")[0].split(" (")[0] or "Unknown"


def _clock(seconds):
    if not isinstance(seconds, (int, float)) or seconds < 0:
        return ""
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    m, sec = divmod(rest, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def _probe_media(host, path: str, shell, stack):
    """Tracks and container facts, from ffprobe in the jail."""
    def on_frame(payload: bytes):
        try:
            info = json.loads(payload)
        except ValueError:
            return
        if isinstance(info, dict):
            host._show_media_info(path, shell, stack, info)

    def on_done(ok: bool, error: str):
        if not ok:
            log.debug("probe failed (%s): %s", error[:200], path)
            widget = stack.widget(1)
            if isinstance(widget, QLabel):
                widget.setText("Stream details are not available "
                               "for this file.")
                host._path_actions(shell.inspector, path)

    host._probe_request.start(
        path, {"op": "probe", "name": os.path.basename(path)}, on_frame, on_done,
    )


def _track_details(host, st: dict) -> str:
    bits = []
    if st.get("type") == "video":
        if st.get("width") and st.get("height"):
            bits.append(f"{st['width']} × {st['height']}")
        if st.get("fps"):
            bits.append(f"{st['fps']:g} fps")
        if st.get("color_transfer") in ("smpte2084", "arib-std-b67"):
            bits.append("HDR (PQ)" if st["color_transfer"] == "smpte2084"
                        else "HDR (HLG)")
        if st.get("bits") and str(st["bits"]).isdigit() and int(st["bits"]) > 8:
            bits.append(f"{st['bits']}-bit")
    elif st.get("type") == "audio":
        layout = st.get("layout") or (f"{st['channels']} ch"
                                      if st.get("channels") else "")
        if layout:
            bits.append({"stereo": "Stereo", "mono": "Mono",
                         "5.1(side)": "5.1", "7.1(wide)": "7.1"}.get(
                             layout, layout))
        try:
            bits.append(f"{int(st['sample_rate']) / 1000:g} kHz")
        except (TypeError, ValueError, KeyError):
            pass
    if st.get("title"):
        bits.append(st["title"])
    return "  ·  ".join(bits)


def _show_media_info(host, path: str, shell, stack, info: dict):
    streams = [s for s in info.get("streams") or [] if isinstance(s, dict)]
    chapters = [c for c in info.get("chapters") or [] if isinstance(c, dict)]
    attachments = [s for s in streams if s.get("type") == "attachment"
                   or s.get("attached_pic")]
    tracks = [s for s in streams if s not in attachments]
    cover_only = len(attachments) == 1 and attachments[0].get("attached_pic")
    duration = info.get("duration")
    try:
        size = views.human_size(os.path.getsize(path))
    except OSError:
        size = None
    container = host._short_codec(info["format"]) if info.get("format") else None
    video = next((s for s in tracks if s.get("type") == "video"), {})
    shell.bar.set_stats([
        ("Duration", host._clock(duration) or None),
        ("Resolution", f"{video['width']} × {video['height']}"
         if video.get("width") and video.get("height") else None),
        ("Frame Rate", f"{video['fps']:g} fps" if video.get("fps") else None),
        ("Streams", len(tracks) if len(tracks) > 1 else None),
        ("Chapters", len(chapters) if chapters else None),
        ("Format", container),
        ("Size", size),
    ])
    if host._media_controls is not None:
        host._media_controls["info"] = info
        labels = host._media_controls.get("set_audio_labels")
        if labels is not None:
            title_lbl, sub_lbl = labels
            if info.get("title"):
                title_lbl.setText(info["title"])
            sub = "  ·  ".join(
                x for x in (info.get("artist"), info.get("album")) if x)
            sub_lbl.setText(sub)

    tree = QTreeWidget()
    tree.setColumnCount(5)
    tree.setHeaderLabels(["#", "Codec", "Language", "Details", ""])
    tree.setFrameShape(QFrame.NoFrame)
    tree.setRootIsDecorated(False)
    tree.setUniformRowHeights(True)
    header = tree.header()
    header.setStretchLastSection(False)
    for col, mode in ((0, QHeaderView.ResizeToContents),
                      (1, QHeaderView.ResizeToContents),
                      (2, QHeaderView.ResizeToContents),
                      (3, QHeaderView.Stretch),
                      (4, QHeaderView.ResizeToContents)):
        header.setSectionResizeMode(col, mode)
    groups = (("video", "Video"), ("audio", "Audio"),
              ("subtitle", "Subtitles"), ("data", "Data"))
    bold = QFont(tree.font())
    bold.setBold(True)
    first_track = None
    number = 0
    for kind, title in groups:
        members = [s for s in tracks if s.get("type") == kind]
        if not members:
            continue
        head = QTreeWidgetItem(tree, [f"{title}  {len(members)}"])
        head.setFirstColumnSpanned(True)
        head.setFont(0, bold)
        head.setFlags(Qt.ItemIsEnabled)
        head.setForeground(0, QColor(host.theme["text_bright"]))
        for st in members:
            number += 1
            flags = [name for key, name in (
                ("default", "Default"), ("forced", "Forced"),
                ("hearing_impaired", "SDH"), ("commentary", "Commentary"))
                if st.get(key)]
            item = QTreeWidgetItem(tree, [
                str(number), host._short_codec(st.get("codec")),
                host._language(st.get("language")),
                host._track_details(st), "  ".join(flags)])
            item.setFont(1, bold)
            item.setForeground(2, QColor(host.theme["text_dim"]))
            item.setForeground(3, QColor(host.theme["text_faint"]))
            item.setForeground(4, QColor(host.theme["text_muted"]))
            item.setData(0, Qt.UserRole, (number, st))
            first_track = first_track or item
    inspecting = stack.currentIndex() == 1
    old = stack.widget(1)
    # Keep the on-demand analysis page hidden while replacing Streams.
    panel = tree
    if hasattr(shell, "cues"):
        panel = media_inspector.configure(host, shell, tree, host._media_controls, info, video, tracks,
                                          attachments, host._preview_settings)
    stack.insertWidget(1, panel)
    if inspecting:
        stack.setCurrentWidget(panel)
    stack.removeWidget(old)
    old.deleteLater()

    insp = shell.inspector

    def describe(item):
        data = item.data(0, Qt.UserRole) if item is not None else None
        insp.clear()
        meta_fields = (
            ("title", "Title"), ("artist", "Artist"),
            ("album", "Album"), ("album_artist", "Album Artist"),
            ("track", "Track"), ("disc", "Disc"),
            ("date", "Date"), ("genre", "Genre"),
            ("composer", "Composer"), ("publisher", "Label"),
            ("bpm", "BPM"), ("key", "Key"), ("replaygain", "ReplayGain"),
            ("comment", "Comment"),
        )
        if any(info.get(k) for k, _ in meta_fields):
            insp.section("Metadata")
            for key, label in meta_fields:
                if key == "album_artist" and info.get(key) == info.get("artist"):
                    continue
                if info.get(key):
                    insp.kv(label, info[key])
        if hasattr(shell, "audio_cues"):
            shell.audio_cues.attach(insp)
        if data:
            n, st = data
            stream_type = st["type"].title()
            insp.section(stream_type, f"Stream {n}" if len(tracks) > 1 else "")
            codec = host._short_codec(st.get("codec"))
            insp.kv("Codec", codec)
            if st.get("codec_id") and st["codec_id"].lower() != codec.lower().replace(".", ""):
                insp.kv("Codec ID", st["codec_id"])
            if st.get("profile"):
                insp.kv("Profile", st["profile"])
            if st.get("title"):
                insp.kv("Name", st["title"])
            if language := host._language(st.get("language")):
                insp.kv("Language", language)
            if st.get("width"):
                insp.kv("Resolution", f"{st['width']} × {st['height']}")
            if st.get("fps"):
                insp.kv("Frame Rate", f"{st['fps']:g} fps")
            if hasattr(shell, "cues") and st.get("type") == "video":
                transfer = st.get("color_transfer")
                if transfer:
                    insp.kv("Transfer", {"smpte2084": "HDR (PQ)", "arib-std-b67": "HDR (HLG)"}.get(transfer, transfer))
                for key, label in (("color_primaries", "Primaries"), ("color_space", "Colour Space"), ("bits", "Bit Depth")):
                    if st.get(key):
                        insp.kv(label, st[key])
            if st.get("pix_fmt"):
                insp.kv("Pixel Format", st["pix_fmt"])
            if st.get("layout") or st.get("channels"):
                insp.kv("Channels", st.get("layout") or st.get("channels"))
            if st.get("sample_rate"):
                try:
                    insp.kv("Sample Rate",
                            f"{int(st['sample_rate']) / 1000:g} kHz")
                except ValueError:
                    pass
            if st.get("bit_rate") and str(st["bit_rate"]).isdigit():
                insp.kv("Bit Rate", f"{int(st['bit_rate']) // 1000:,} kb/s")
            if st["type"] == "audio":
                media_inspector.audio_details(host, insp, st, chapters)
        insp.section("Container")
        insp.kv("Format", info.get("format") or "—")
        if duration:
            insp.kv("Duration", host._clock(duration))
        if info.get("bit_rate") and str(info["bit_rate"]).isdigit():
            insp.kv("Bit Rate", f"{int(info['bit_rate']) // 1000:,} kb/s")
        if info.get("encoder"):
            insp.kv("Encoder", info["encoder"])
        if cover_only:
            insp.kv("Cover Art", attachments[0].get("codec") or "Embedded")
        if chapters:
            insp.section("Chapters", str(len(chapters)))
            insp.symbols([
                ("§", c.get("title") or f"Chapter {i + 1}",
                 host._clock(c.get("start")), 0,
                 (lambda t=c["start"]: media_inspector.seek(host, int(t * 1000)))
                 if hasattr(shell, "cues") and isinstance(c.get("start"), (int, float))
                 and 0 <= c["start"] < 2_147_483 else None)
                for i, c in enumerate(chapters[:60])])
        if attachments and not cover_only:
            insp.section("Attachments", str(len(attachments)))
            insp.items([(host._file_icon(a.get("filename") or "file"),
                         a.get("filename") or a.get("codec") or "cover",
                         a.get("mimetype") or "", None)
                        for a in attachments[:20]])
        host._path_actions(insp, path)
        if data:
            shell.status.set_parts(
                [stream_type,
                 html.escape(host._short_codec(st.get("codec"))),
                 html.escape(host._language(st.get("language")))],
                [views.plural(len(attachments), "attachment")
                 if attachments and not cover_only else ""])

    tree.currentItemChanged.connect(lambda cur, _p: describe(cur))
    if first_track is not None:
        tree.setCurrentItem(first_track)
    else:
        describe(None)


def _copy_media_meta(host, info: dict):
    lines = []
    for key, label in (
        ("title", "Title"), ("artist", "Artist"), ("album", "Album"),
        ("track", "Track"), ("date", "Date"), ("genre", "Genre"),
        ("format", "Format"),
    ):
        if info.get(key):
            lines.append(f"{label}: {info[key]}")
    if info.get("duration"):
        lines.append(f"Duration: {host._clock(info['duration'])}")
    QApplication.clipboard().setText("\n".join(lines))
    host.notify("Metadata copied")
