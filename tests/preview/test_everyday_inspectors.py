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

    def test_print_size_recalculates_units_and_exports(self):
        shell = self.w._make_shell(self.w._file_icon("test.png"))
        self.w.current_path = str(self.root / "test.png")
        tools.print_size(self.w, shell.inspector, 3000, 1500)
        self.button("150 PPI").click()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertIn("508 × 254 mm", [label.text() for label in shell.inspector.findChildren(QLabel)])
        with (patch.object(tools.PromptDialog, "get_item", return_value=("JPEG", True)),
              patch.object(tools.PromptDialog, "get_int", return_value=(600, True))):
            self.button("Export As…").click()
        self.assertEqual(self.w._action_job.request, {
            "op": "image_export", "action": "Export As…", "format": "JPEG", "width": 600,
        })
        tools.print_size(self.w, shell.inspector, 0, 800)
        self.assertEqual(
            sum(
                b.text() == "Export As…"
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
            group.child(1).child(0).setSelected(True)
            self.button("Copy Artwork").click()
            self.assertEqual(self.w._action_job.request["layers"], [1, 3])
            with patch.object(tools.PromptDialog, "get_int", return_value=(300, True)):
                self.button("Export Layers…").click()
            self.assertEqual(self.w._action_job.request["layers"], [1, 3])
            self.assertEqual(self.w._action_job.request["width"], 300)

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

    def test_appimage_save_as_suggests_the_app_name_and_keeps_the_original(self):
        from qv.preview import file_tools

        path = self.root / "Studio-1.4-linux-x64.AppImage"
        contents = b"\x7fELF\x02\x01\x01\0AI\x02"
        path.write_bytes(contents)
        self.w.show_files([str(path)])
        self.w._render_job.frame(json.dumps({
            "kind": "AppImage", "app_name": "Studio / Editor",
            "headers": ["Contents"], "rows": [["studio.desktop"], ["AppRun"]],
        }).encode())
        target = self.root / "Studio Editor.AppImage"
        with patch.object(file_tools.QFileDialog, "getSaveFileName", return_value=(str(target), "")) as dialog:
            save = self.button("Save AppImage…")
            save.click()
        self.assertEqual(dialog.call_args.args[2].split("/")[-1], target.name)
        from PySide6.QtTest import QTest
        for _ in range(100):
            if target.exists() and save.isEnabled():
                break
            QTest.qWait(10)
        self.assertEqual(target.read_bytes(), contents)
        self.assertEqual(path.read_bytes(), contents)
        self.assertFalse(target.stat().st_mode & 0o111)
        target.write_bytes(b"existing")
        with (patch.object(file_tools.QFileDialog, "getSaveFileName", return_value=(str(target), "")),
              patch.object(self.w, "notify") as notify):
            save.click()
            for _ in range(100):
                if notify.called:
                    break
                QTest.qWait(10)
            self.assertIn("Choose a new filename", notify.call_args.args[0])
        self.assertEqual(target.read_bytes(), b"existing")

    def test_appimage_can_be_saved_when_contents_are_unavailable(self):
        path = self.root / "Studio-1.4-linux-x64.AppImage"
        path.write_bytes(b"\x7fELF\x02\x01\x01\0AI\x02")
        self.w.show_files([str(path)])
        self.w._render_job.done(False, "Install squashfs-tools to list AppImages.")
        self.assertTrue(self.button("Save AppImage…").isEnabled())
        self.assertEqual(self.w._shell.body().tabText(0), "Overview")
