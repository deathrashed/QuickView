"""Interactive print, vector and stream details on the shared inspector."""

import json
import unittest
from unittest.mock import patch

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QLabel, QPushButton

from qv.images import tools, vector
from qv.media import inspector
from tests.images.test_vector import SVG, source
from tests.preview import test_data_views
from tests.support.qt import app


class EverydayInspectors(unittest.TestCase):
    setUp = test_data_views.DataViews.setUp

    def button(self, label):
        return next(
            b
            for b in self.w._shell.inspector.findChildren(QPushButton)
            if b.text() == label
        )

    def test_print_size_recalculates_units_and_copies_the_current_preset(self):
        shell = self.w._make_shell(self.w._file_icon("test.png"))
        tools.print_size(self.w, shell.inspector, 3000, 1500)
        with patch.object(self.w, "_copy_text") as copy:
            self.button("Copy Print Size").click()
            self.assertEqual(
                copy.call_args.args[0], "254 × 127 mm · 10 × 5 in · 300 PPI"
            )
            self.button("150 PPI").click()
            app.sendPostedEvents(None, QEvent.DeferredDelete)
            self.button("Copy Print Size").click()
            self.assertEqual(
                copy.call_args.args[0], "508 × 254 mm · 20 × 10 in · 150 PPI"
            )
        tools.print_size(self.w, shell.inspector, 0, 800)
        self.assertEqual(
            sum(
                b.text() == "Copy Print Size"
                for b in shell.inspector.findChildren(QPushButton)
            ),
            1,
        )

    def test_svg_actions_copy_the_current_selection_and_viewbox(self):
        path = self.root / "test.svg"
        path.write_bytes(SVG)
        self.w.show_files([str(path)])
        from PySide6.QtGui import QPixmap

        self.w._display_image(str(path), QPixmap(60, 30), "60×30")
        self.w._probe_job.frame(json.dumps(vector.inspect_svg(source(SVG))).encode())
        shell = self.w._shell
        with patch.object(self.w, "_copy_text") as copy:
            self.button("Copy ViewBox").click()
            self.assertEqual(copy.call_args.args[0], "0 0 60 30")
            self.button("View Layers").click()
            self.assertEqual(shell.current_mode, "Layers")
            group = shell.svg_layers.topLevelItem(0)
            shell.svg_layers.setCurrentItem(group.child(1).child(0))
            self.button("Copy Layer").click()
            self.assertIn("Layer: curve", copy.call_args.args[0])
            self.assertIn("Stroke: blue", copy.call_args.args[0])
            shell.svg_layers.setCurrentItem(group.child(0))
            self.button("Copy Layer").click()
            self.assertIn("Fill: #ff0000", copy.call_args.args[0])
            self.assertNotIn("Stroke:", copy.call_args.args[0])

    def test_audio_details_copy_selected_encoding_and_valid_chapter_starts(self):
        shell = self.w._make_shell(self.w._file_icon("test.flac"))
        panel = shell.inspector
        panel.section("Audio")
        stream = {
            "type": "audio",
            "codec": "FLAC",
            "layout": "stereo",
            "sample_rate": "48000",
            "bits": "24",
        }
        chapters = [{"start": 0, "title": "Intro"}, {"start": None}, {"start": 61.25}]
        inspector.audio_details(self.w, panel, stream, chapters)
        self.assertIn(
            "Bit Depth", [label.text() for label in panel.findChildren(QLabel)]
        )
        with patch.object(self.w, "_copy_text") as copy:
            self.button("Copy Stream").click()
            self.assertEqual(copy.call_args.args[0], "FLAC · Stereo · 48 kHz · 24-bit")
            self.button("Copy Chapters").click()
            self.assertEqual(copy.call_args.args[0], "0:00 Intro\n1:01 Chapter 3")
        panel.clear()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        panel.section("Audio")
        inspector.audio_details(self.w, panel, {"type": "audio", "bits": "0"}, [])
        self.assertNotIn(
            "Bit Depth", [label.text() for label in panel.findChildren(QLabel)]
        )
        self.assertFalse(panel.findChildren(QPushButton, "inspAction"))
