"""Keyboard controls and space-aware navigation in the preview shell."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QPushButton

from qv.app import window
from qv.preview import navigation, views
from qv.preview.quick_actions import ActionSearch
from tests.support.qt import app


class NavigationControls(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.w = window.QuickView()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.pool.shutdown)
        self.path = Path(root.name) / "Notes & Photos" / "Summer" / "One" / "Two" / "File.txt"
        self.w.current_path = str(self.path)
        self.w.current_kind = "text"
        self.shell = self.w._shell = views.Shell(
            self.w.theme, "folder", [f"Mode {i}" for i in range(25)]
        )
        self.addCleanup(self.shell.deleteLater)

    def test_grip_and_keyboard_resize_have_a_reset(self):
        self.shell.show()
        app.processEvents()
        divider = self.shell.divider
        image = divider.grab().toImage()
        self.assertNotEqual(image.pixelColor(image.rect().center()), image.pixelColor(image.width() // 2, 5))
        QTest.keyClick(divider, Qt.Key_Left)
        self.assertGreater(self.shell.side_width, self.shell.initial_width)
        self.assertIn(str(self.shell.side_width), divider.accessibleDescription())
        QTest.keyClick(divider, Qt.Key_Home)
        self.assertEqual(self.shell.side_width, self.shell.initial_width)

    def test_overflow_only_lists_hidden_parents_and_keeps_exact_destinations(self):
        navigation.breadcrumbs(self.w, self.shell, self.path)
        self.shell.show()
        bar = self.shell.path_bar
        more = next(b for b in bar.findChildren(QPushButton) if b.accessibleName() == "Parent Folders")
        counts = []
        for width in (1250, 480):
            self.shell.resize(width, 580)
            app.processEvents()
            visible = {b.accessibleName() for b in bar.findChildren(QPushButton) if b.isVisible()}
            hidden = [str(folder) for folder in self.path.parents if str(folder) not in visible]
            more.menu().aboutToShow.emit()
            actions = [a for a in more.menu().actions() if a.isVisible()]
            self.assertEqual([a.data() for a in actions], hidden)
            counts.append(len(actions))
        self.assertGreater(counts[1], counts[0])
        with patch.object(self.w, "show_files") as show:
            action = next(a for a in actions if a.data().endswith("Notes & Photos"))
            action.trigger()
            show.assert_called_once_with([action.data()])

    def test_commands_skip_headings_scroll_and_run_the_selected_view(self):
        with patch.object(self.w, "_file_actions", return_value=[]):
            dialog = ActionSearch(self.w)
        dialog.show()
        app.processEvents()
        results = dialog.results
        items = [results.item(i) for i in range(results.count())]
        headings = [item.text() for item in items if not item.flags() & Qt.ItemIsSelectable]
        self.assertIn("Views", headings)
        self.assertIn("Preview", headings)
        self.assertGreater(results.verticalScrollBar().maximum(), 0)
        selectable = [item.text() for item in items if item.flags() & Qt.ItemIsSelectable]
        for i, label in enumerate(selectable):
            if i:
                QTest.keyClick(dialog.search, Qt.Key_Down)
            self.assertEqual(results.currentItem().text(), label)
        self.assertGreater(results.verticalScrollBar().value(), 0)
        dialog.search.setText("mode 24")
        QTest.keyClick(dialog.search, Qt.Key_Return)
        self.assertEqual(self.shell.current_mode, "Mode 24")

    def test_palette_uses_configured_shortcut_and_explains_no_matches(self):
        self.w._keys["pin_key"].setKey(window.QKeySequence("Ctrl+Alt+J"))
        with patch.object(self.w, "_file_actions", return_value=[]):
            dialog = ActionSearch(self.w)
        dialog.show()
        dialog.search.setText("pin window")
        app.processEvents()
        self.assertEqual([b.text() for b in dialog.findChildren(QLabel, "keycap") if b.isVisible()],
                         ["Ctrl", "Alt", "J"])
        dialog.search.setText("noSuchAction")
        QTest.keyClick(dialog.search, Qt.Key_Return)
        self.assertTrue(dialog.isVisible())
        self.assertEqual(dialog.results.count(), 0)
        self.assertIn("No Results", [b.text() for b in dialog.findChildren(QLabel) if b.isVisible()])
        QTest.keyClick(dialog.search, Qt.Key_Escape)
        self.assertFalse(dialog.isVisible())

    def test_preview_command_runs_only_for_the_original_selection(self):
        for changed in (True, False):
            with patch.object(self.w, "_file_actions", return_value=[]):
                dialog = ActionSearch(self.w)
            dialog.open()
            dialog.search.setText("pin window")
            if changed:
                self.w.current_path = str(self.path.with_name("New.txt"))
            QTest.keyClick(dialog.search, Qt.Key_Return)
            self.assertEqual(self.w._pinned, not changed)
