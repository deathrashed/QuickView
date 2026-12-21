"""Selection feedback and delayed placeholders in real preview layouts."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QPropertyAnimation, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from qv.app import window
from qv.desktop import theme
from qv.preview import views
from tests.support.qt import Job, app


class ModeIndicator(unittest.TestCase):
    def test_rapid_changes_leave_only_the_latest_fade(self):
        from qv.preview.layout import Transition

        shell = views.Shell(theme.QUICKLOOK, "text-plain", ("Tree", "Source"),
                            preferences={"animation_ms": 250, "reduced_motion": "off"})
        self.addCleanup(shell.deleteLater)
        shell.set_body(QLabel("Example"))
        shell.show()
        app.processEvents()
        for mode in ("Source", "Tree", "Source"):
            shell.activate_mode(mode)
        self.assertEqual(sum(w.isVisible() for w in shell.findChildren(Transition)), 1)

    def test_marker_tracks_the_chosen_mode_and_respects_motion_preferences(self):
        for reduce in ("off", "on"):
            with self.subTest(reduce=reduce):
                prefs = {"animation_ms": 250, "reduced_motion": reduce}
                shell = views.Shell(theme.QUICKLOOK, "text-plain", ("Tree", "Source"), preferences=prefs)
                self.addCleanup(shell.deleteLater)
                shell.resize(800, 520)
                shell.show()
                app.processEvents()
                tree, source = shell.segmented.findChildren(QPushButton)
                QTest.mouseClick(source, Qt.LeftButton)
                self.assertEqual(shell.current_mode, "Source")
                self.assertTrue(source.isChecked())
                slide = shell.segmented.findChild(QPropertyAnimation)
                if reduce == "on":
                    self.assertIsNone(slide)
                    continue
                self.assertIsNotNone(slide)
                marker = slide.targetObject()
                self.assertTrue(marker.isVisible())
                self.assertTrue(marker.testAttribute(Qt.WA_TransparentForMouseEvents))
                self.assertEqual(marker.geometry().center().x(), tree.geometry().center().x())
                slide.setCurrentTime(100)
                middle = marker.geometry().center().x()
                self.assertLess(tree.geometry().center().x(), middle)
                self.assertLess(middle, source.geometry().center().x())
                QTest.mouseClick(tree, Qt.LeftButton)
                self.assertEqual(marker.geometry().center().x(), middle)
                slide.setCurrentTime(250)
                self.assertEqual(marker.geometry().center().x(), tree.geometry().center().x())
                self.assertEqual(shell.current_mode, "Tree")


class DelayedLoading(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "Example.txt"
        self.path.write_text("Example")
        self.w = window.QuickView()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.pool.shutdown)
        self.addCleanup(self.w.dismiss)

    def check_delayed_rows(self, parent):
        rows = parent.findChild(QWidget, "loadingRows")
        self.assertIsNotNone(rows)
        self.assertFalse(rows.isVisibleTo(parent))
        QTest.qWait(260)
        self.assertTrue(rows.isVisibleTo(parent))
        self.assertEqual(rows.focusPolicy(), Qt.NoFocus)
        image = rows.grab().toImage()
        x = round(8 * image.devicePixelRatio())
        self.assertNotEqual(image.pixelColor(x, x), image.pixelColor(x, image.height() - 1))
        return rows

    def test_slow_folder_keeps_listing_available_until_scan_replaces_the_rows(self):
        with patch.object(window, "QThreadPool") as pool:
            self.w.show_files([str(self.path.parent)])
            inspector = self.w._shell.inspector
            app.processEvents()
            browse = self.w._shell.filters
            start = browse.mapTo(inspector, browse.rect().topLeft())
            self.check_delayed_rows(inspector)
            self.assertEqual(browse.mapTo(inspector, browse.rect().topLeft()), start)
            self.assertEqual(self.w._folder_item_path(self.w._folder_view.currentItem()), str(self.path))
            pool.globalInstance().start.call_args.args[0]()
        QTest.qWait(10)
        self.assertIsNone(inspector.findChild(QWidget, "loadingRows"))

    def test_slow_document_keeps_loading_text_and_replaces_rows_on_result(self):
        with patch.object(window, "SandboxJob", Job):
            self.w.show_files([str(self.path)])
            loading = self.w.content.currentWidget()
            rows = self.check_delayed_rows(loading)
            self.assertAlmostEqual(rows.geometry().center().x(), loading.rect().center().x(), delta=1)
            self.assertIn("Loading preview…", [label.text() for label in loading.findChildren(QLabel)])
            self.w._render_job.frame(b'{"text":"Example"}')
            self.assertIsNone(self.w.content.currentWidget().findChild(QWidget, "loadingRows"))

    def test_loading_spinner_stops_when_hidden_and_respects_reduced_motion(self):
        from PySide6.QtCore import QTimer

        for reduce in ("off", "on"):
            with self.subTest(reduce=reduce), patch.dict(window.SETTINGS, reduced_motion=reduce):
                self.w._clear_widgets()
                self.w._show_loading()
                self.w.show()
                QTest.qWait(250)
                card = self.w.content.currentWidget()
                spinner = card.findChild(QWidget, "busyIndicator")
                self.assertEqual(bool(spinner and spinner.isVisible()), reduce == "off")
                if reduce == "off":
                    timer = spinner.findChild(QTimer)
                    self.assertTrue(timer.isActive())
                    card.hide()
                    self.assertFalse(timer.isActive())

    def test_missing_archive_volume_replaces_loading_with_recovery_message(self):
        with patch.object(window, "SandboxJob", Job):
            path = self.path.with_name("recording.7z.002")
            path.touch()
            self.w.show_archive(str(path), "application/x-7z-compressed")
            self.w._render_job.done(False, "Incomplete archive")
            self.assertIsInstance(self.w.content.currentWidget(), QLabel)
            self.assertIn("Missing recording.7z.001", self.w.content.currentWidget().text())
