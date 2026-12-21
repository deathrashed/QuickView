"""Settings controls keep edits staged while navigating and searching."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QListView, QRadioButton

from qv.app import profiles
from qv.app.settings import Settings
from qv.desktop import config
from tests.support.qt import app


class Components(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "quickview.conf"
        override = patch.object(config, "CONFIG_FILE", str(self.path))
        override.start()
        self.addCleanup(override.stop)
        self.dialog = Settings()
        self.addCleanup(self.dialog.deleteLater)
        self.addCleanup(self.dialog.close)
        self.dialog.show()
        app.processEvents()

    def page(self, name):
        nav = self.dialog.nav
        nav.setCurrentItem(nav.findItems(name, Qt.MatchExactly)[0])
        app.processEvents()

    def test_find_an_option_without_staging_the_filter_or_saving(self):
        self.page("Appearance")
        combo = self.dialog.fields["panel_theme"]
        for i in range(12):
            combo.addItem(f"Night Sky {i}", f"vs-sky-{i}")
        combo.setFocus()
        QTest.keyClick(combo, Qt.Key_Down, Qt.AltModifier)
        app.processEvents()
        popup = QApplication.activePopupWidget()
        self.assertIsNotNone(popup)
        query = popup.findChild(QLineEdit)
        self.assertIsNotNone(query)
        self.assertTrue(query.hasFocus())
        QTest.keyClicks(query, "sKY 1")
        choices = popup.findChild(QListView)
        self.assertEqual(choices.model().rowCount(), 3)
        self.assertEqual(combo.currentData(), "quicklook")
        QTest.keyClick(query, Qt.Key_Down)
        QTest.keyClick(query, Qt.Key_Return)
        app.processEvents()
        self.assertEqual(combo.currentData(), "vs-sky-10")
        self.assertIsNone(QApplication.activePopupWidget())
        self.assertFalse(self.path.exists())
        self.assertTrue(self.dialog.isVisible())
        self.assertEqual(self.dialog.changes()["panel_theme"], "vs-sky-10")

    def test_cancel_an_empty_result_and_reopen_to_the_current_choice(self):
        self.page("Accessibility")
        combo = self.dialog.fields["global_font"]
        for i in range(8):
            combo.addItem(f"Sample Font {i}", f"sample-{i}")
        combo.setFocus()
        combo.showPopup()
        app.processEvents()
        popup = QApplication.activePopupWidget()
        self.assertIsNotNone(popup)
        query = popup.findChild(QLineEdit)
        self.assertIsNotNone(query)
        query.setText("Unlisted font name")
        self.assertTrue(any(widget.isVisible() and widget.text() == "No Matches"
                            for widget in popup.findChildren(QLabel)))
        QTest.keyClick(query, Qt.Key_Return)
        self.assertTrue(popup.isVisible())
        QTest.keyClick(query, Qt.Key_Escape)
        self.assertFalse(popup.isVisible())
        self.assertTrue(self.dialog.isVisible())
        self.assertEqual(combo.currentData(), "system")
        combo.showPopup()
        app.processEvents()
        popup = QApplication.activePopupWidget()
        self.assertEqual(popup.findChild(QLineEdit).text(), "")
        choices = popup.findChild(QListView)
        self.assertEqual(choices.currentIndex().data(), combo.currentText())
        combo.hidePopup()

    def test_popup_uses_the_theme_and_pointer_selection_after_a_quick_reopen(self):
        from tests.desktop.test_theme import contrast

        self.page("Appearance")
        combo = self.dialog.fields["icon_theme"]
        for i in range(12):
            combo.addItem(f"Local Theme {i}", f"local-{i}")
        combo.showPopup()
        combo.hidePopup()
        combo.showPopup()
        QTest.qWait(20)
        popup = QApplication.activePopupWidget()
        choices = popup.findChild(QListView)
        image = popup.grab().toImage()
        background = image.pixelColor(image.width() // 2, image.height() - 5)
        self.assertGreaterEqual(contrast(background, choices.palette().text().color()), 4.5)
        popup.findChild(QLineEdit).setText("Local Theme 7")
        app.processEvents()
        QTest.mouseClick(choices.viewport(), Qt.LeftButton,
                         pos=choices.visualRect(choices.currentIndex()).center())
        self.assertEqual(combo.currentData(), "local-7")
        self.assertIsNone(QApplication.activePopupWidget())

    def test_show_in_leaves_clear_space_before_each_label(self):
        for button in self.dialog.fields["show_in"].group.buttons():
            image = button.grab().toImage()
            y = image.height() // 2
            self.assertEqual(len({image.pixel(x, y) for x in range(3, 9)}), 1, button.text())

    def test_choice_group_navigates_with_arrows_and_resets_with_its_section(self):
        self.page("Data")
        field = self.dialog.fields["data_view"]
        options = field.findChildren(QRadioButton)
        self.assertEqual([b.text() for b in options], ["Rendered", "Split With Source"])
        field.setFocus()
        self.assertTrue(options[0].hasFocus())
        QTest.keyClick(options[0], Qt.Key_Right)
        self.assertEqual(self.dialog.changes()["data_view"], "split")
        self.assertEqual([b.isChecked() for b in options], [False, True])
        self.dialog.reset.click()
        self.assertEqual(field.currentData(), "table")
        self.assertTrue(options[0].isChecked())
        profiles.stage(self.dialog, {"data_view": "split"})
        self.assertTrue(options[1].isChecked())

    def test_large_controls_also_enlarge_the_full_radio_hit_area(self):
        self.page("Images")
        field = self.dialog.fields["image_background"]
        choices = field.findChildren(QRadioButton)
        self.dialog.fields["large_controls"].setChecked(True)
        app.processEvents()
        self.assertGreaterEqual(choices[-1].height(), 30)
        QTest.mouseClick(choices[-1], Qt.LeftButton,
                         pos=choices[-1].rect().bottomRight() - QPoint(2, 2))
        self.assertEqual(field.currentData(), "black")

    def test_search_matches_the_section_and_option_and_can_refine_with_ctrl_f(self):
        dialog = self.dialog
        dialog.search.setText("data split")
        self.assertEqual(dialog.results.item(0).text(), "Default Data View\nData")
        self.assertEqual(dialog.results.accessibleDescription(), "1 Result")
        QTest.keyClick(dialog, Qt.Key_F, Qt.ControlModifier)
        QTest.keyClicks(dialog.search, "images checker")
        self.assertEqual(dialog.search.text(), "images checker")
        self.assertEqual(dialog.results.item(0).text(), "Background\nImages")
        QTest.keyClick(dialog.search, Qt.Key_Return)
        self.assertEqual(dialog.nav.currentItem().text(), "Images")
        self.assertEqual(dialog.fields["image_background"].currentData(), "panel")
        self.assertFalse(self.path.exists())
