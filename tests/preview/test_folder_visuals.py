"""Folder filters shown as pills, a range slider, trend, rings, treemap style and notices."""

import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton, QWidget

from qv.app import window as q
from qv.desktop import config
from qv.preview import gauges, views
from tests.preview import test_data_views
from tests.preview.test_breakdown import Breakdown
from tests.preview.test_folder_tools import Folder
from tests.support.qt import app


class Filters(Folder):
    scanned, tab = Breakdown.scanned, Breakdown.tab

    def listed(self):
        return sorted(entry[0] for entry in self.w._filtered_folder_entries())

    def pills(self):
        bar = self.w._shell.findChild(QWidget, "filterPills")
        app.processEvents()
        return bar, [b.text() for b in bar.findChildren(QPushButton) if not b.isHidden()]

    def test_active_filters_show_as_pills_that_remove_themselves(self):
        self.scanned()
        bar, names = self.pills()
        self.assertTrue(bar.isHidden())
        self.w._shell.filters.name.setText("notes")
        bar, names = self.pills()
        self.assertFalse(bar.isHidden())
        self.assertEqual(names, ["Name: notes ✕", "Clear All"])
        next(b for b in bar.findChildren(QPushButton) if b.text() == "Name: notes ✕").click()
        self.assertEqual(self.w._shell.filters.name.text(), "")
        self.assertTrue(self.pills()[0].isHidden())

    def test_dragging_the_size_range_filters_files_and_clear_all_brings_them_back(self):
        self.write("big.bin", 9000)
        self.write("mid.txt", 4000)
        panel = self.scanned()
        slider = panel.findChild(gauges.RangeSlider)
        self.assertEqual(slider.values, [3000, 4000, 9000])
        QTest.keyClick(slider, Qt.Key_Right)  # the low handle, one file up
        self.assertEqual(slider.picked(), (4000, 9000))
        self.assertEqual(self.listed(), ["big.bin", "mid.txt"])
        bar, names = self.pills()
        self.assertEqual(len(names), 2)
        self.assertTrue(names[0].startswith("Size:"), names)
        next(b for b in bar.findChildren(QPushButton) if b.text() == "Clear All").click()
        self.assertEqual(len(self.listed()), 5)
        self.assertEqual(slider.picked(), (3000, 9000))


class Charts(Folder):
    scanned, tab = Breakdown.scanned, Breakdown.tab

    def test_folder_shows_what_changed_this_week_as_a_trend(self):
        self.write("old.md", 500, days=30)
        panel = self.scanned()
        trend = panel.findChild(QWidget, "sizeTrend")
        self.assertEqual(trend.points[-1], 10500)
        self.assertEqual(trend.points[0], 0)
        self.assertEqual(trend.points[-8], 500)
        self.assertIn("this week", trend.accessibleName())

    def test_nested_rings_compare_disk_folder_and_recent_change(self):
        panel = self.scanned()
        rings = panel.findChild(QWidget, "nestedRings")
        self.assertEqual([name for name, *_ in rings.parts], ["Disk Used", "This Folder", "Changed This Week"])
        self.assertTrue(all(0 <= part <= 1 for _, part, _ in rings.parts))

    def test_treemap_is_a_third_chart_style(self):
        with patch.object(config, "CONFIG_FILE", str(self.root / ".qv.conf")), \
                patch.dict(q.SETTINGS, {"breakdown_chart": "ring"}):
            panel = self.scanned()
            blocks = panel.findChild(QWidget, "shareBlocks")
            self.assertTrue(blocks.isHidden())
            next(b for b in panel.findChildren(QPushButton) if b.text() == "Treemap").click()
            self.assertFalse(blocks.isHidden())
            self.assertTrue(panel.findChild(QWidget, "contentsRing").isHidden())
            self.assertIn("breakdown_chart = treemap", (self.root / ".qv.conf").read_text())


class Tables(unittest.TestCase):
    setUp = test_data_views.DataViews.setUp
    preview = test_data_views.DataViews.preview

    def test_each_number_column_has_a_tiny_trend(self):
        shell = self.preview("t.csv", "name,up,down\n" + "".join(f"a{i},{i},{9 - i}\n" for i in range(10)))
        trends = shell.inspector.findChildren(QWidget, "columnTrend")
        self.assertEqual([t.accessibleName() for t in trends],
                         ["up across 10 rows", "down across 10 rows"])


class Notices(Folder):
    def test_notices_drop_from_the_top_and_long_work_spins(self):
        self.open()
        self.w.panel.resize(900, 600)
        self.w.notify("Creating archive…", "busy")
        toast = self.w.toast
        self.assertLess(toast.y(), 100)
        self.assertTrue(toast.spin.isActive())
        self.w.notify("Archive created")
        self.assertFalse(toast.spin.isActive())

    def test_counting_a_folder_shows_loading_dots(self):
        self.write("a.txt", 10)
        self.open()
        self.assertIsNotNone(self.w._shell.inspector.findChild(views.QWidget, "loadingDots"))
