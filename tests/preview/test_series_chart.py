"""Inspect plotted data and select the corresponding visible table rows."""

import math
import unittest

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QTableWidget, QTableWidgetItem, QToolTip

from qv.desktop.theme import QUICKLOOK
from qv.preview.data_views import SeriesChart
from qv.preview.file_tools import filter_rows
from tests.support.qt import app


class SeriesCharts(unittest.TestCase):
    def chart(self, mode, rows):
        table = QTableWidget(len(rows), len(rows[0]))
        self.addCleanup(table.deleteLater)
        table.setHorizontalHeaderLabels(["Height", "Time", "Width"][:table.columnCount()])
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                if value is not None:
                    table.setItem(r, c, QTableWidgetItem(str(value)))
        table.setCurrentCell(0, 0)
        chart = table.chart = SeriesChart(table, [True] * table.columnCount(), QUICKLOOK)
        self.addCleanup(chart.deleteLater)
        self.addCleanup(chart.close)
        self.addCleanup(QToolTip.hideText)
        chart.resize(410, 210)
        chart.show()
        chart.kind.setCurrentText(mode)
        app.processEvents()
        self.assertEqual(chart.kind.currentText(), mode)
        return chart

    def test_line_hover_and_keys_include_gaps_without_selecting_on_hover(self):
        chart = self.chart("Line", [(1,), (None,), (7,)])
        self.assertEqual(chart.kind.findText("Scatter"), -1)
        pos = chart.plot().center()
        app.sendEvent(chart, QMouseEvent(QEvent.MouseMove, pos, chart.mapToGlobal(pos),
                                         Qt.NoButton, Qt.NoButton, Qt.NoModifier))
        self.assertIn("Height", QToolTip.text())
        self.assertIn("Missing", QToolTip.text())
        self.assertEqual(chart.table.currentRow(), 0)
        QTest.keyClick(chart, Qt.Key_Right)
        self.assertEqual(chart.table.currentRow(), 2)
        self.assertIn("Row 3", chart.accessibleDescription())

    def test_heatmap_tiles_preserve_source_rows_and_missing_values(self):
        chart = self.chart("Heatmap", [(i if i != 5 else None,) for i in range(20)])
        area = chart.plot()
        self.assertGreater(chart.point(area, 19).y(), chart.point(area, 0).y())
        QTest.mouseClick(chart, Qt.LeftButton, pos=chart.point(area, 5).toPoint())
        self.assertEqual(chart.table.currentRow(), 5)
        self.assertIn("Missing", chart.accessibleDescription())
        QTest.keyClick(chart, Qt.Key_Down)
        self.assertGreater(chart.table.currentRow(), 6)
        QTest.keyClick(chart, Qt.Key_Up)
        self.assertEqual(chart.table.currentRow(), 5)
        filter_rows(chart.table, "1")
        QTest.mouseClick(chart, Qt.LeftButton, pos=chart.point(chart.plot(), 1).toPoint())
        self.assertEqual(chart.table.currentRow(), 10)
        self.assertFalse(chart.grab().isNull())

    def test_dense_series_still_allows_single_row_steps(self):
        chart = self.chart("Area", [(i % 2,) for i in range(5000)])
        for mode in ("Line", "Area"):
            chart.kind.setCurrentText(mode)
            QTest.mouseClick(chart, Qt.LeftButton, pos=chart.plot().center().toPoint())
            row = chart.table.currentRow()
            self.assertAlmostEqual(row, 2500, delta=10)
            QTest.keyClick(chart, Qt.Key_Right)
            self.assertEqual(chart.table.currentRow(), row + 1)
            self.assertFalse(chart.grab().isNull())

    def test_extreme_finite_values_keep_plots_and_intervals_finite(self):
        chart = self.chart("Line", [(-1e308,), (0,), (1e308,)])
        area = chart.plot()
        self.assertEqual(chart.point(area, 1).y(), area.center().y())
        for mode in ("Histogram", "Box Plot"):
            chart.kind.setCurrentText(mode)
            self.assertTrue(all(map(math.isfinite, chart.edges if mode == "Histogram" else chart.five)))
            self.assertFalse(chart.grab().isNull())

    def test_scatter_uses_both_coordinates_and_skips_missing_pairs(self):
        chart = self.chart("Scatter", [(8, 3, 1), (4, None, 2), (2, 3, 3), (None, 1, 4)])
        axes = {c.accessibleName(): c for c in chart.findChildren(QComboBox)}
        self.assertEqual(axes["X Axis"].currentText(), "Time")
        self.assertEqual(axes["Y Axis"].currentText(), "Height")
        QTest.mouseClick(chart, Qt.LeftButton, pos=chart.plot().center().toPoint() + QPoint(0, 40))
        self.assertEqual(chart.table.currentRow(), 2)
        self.assertIn("Time", chart.accessibleDescription())
        self.assertIn("Height", chart.accessibleDescription())
        axes["X Axis"].setCurrentText("Width")
        QTest.keyClick(chart, Qt.Key_Left)
        self.assertEqual(chart.table.currentRow(), 1)
        self.assertIn("Width", chart.accessibleDescription())
        self.assertTrue(chart.caption.isVisible())
        self.assertIn("Row 2", chart.caption.accessibleName())
        filter_rows(chart.table, "not found")
        self.assertIn("No Rows", chart.accessibleDescription())

    def test_histogram_skips_blanks_and_recalculates_after_filtering(self):
        chart = self.chart("Histogram", [(0,), (None,), (0,), (9,), (10,)])
        self.assertIn("2 rows", chart.accessibleDescription())
        QTest.keyClick(chart, Qt.Key_Right)
        self.assertEqual(chart.table.currentRow(), 3)
        self.assertIn("2 rows", chart.accessibleDescription())
        filter_rows(chart.table, "9")
        self.assertIn("1 row", chart.accessibleDescription())
        self.assertIn("9", chart.accessibleDescription())
        self.assertFalse(chart.grab().isNull())

    def test_histogram_interval_is_readable_beside_an_open_inspector(self):
        chart = self.chart("Histogram", [(n,) for n in (436, 675, 942, 762, 551, 530, 484, 491)])
        chart.resize(400, 240)
        QTest.keyClick(chart, Qt.Key_Right)
        app.processEvents()
        self.assertIn("604.667 ≤ x < 773.333", chart.caption.text())

    def test_table_can_select_a_non_representative_row_in_a_histogram_bin(self):
        chart = self.chart("Histogram", [(1, 2), (3, 2), (5, 5)])
        chart.table.setCurrentCell(1, 1)
        self.assertEqual(chart.table.currentRow(), 1)
        self.assertEqual(chart.series.currentText(), "Time")
        self.assertIn("2 rows", chart.accessibleDescription())

    def test_box_plot_shows_inclusive_quartiles_and_handles_one_observation(self):
        chart = self.chart("Box Plot", [(9,), (None,), (1,), (3,), (7,), (5,)])
        for caption in ("Min 1", "Q1 3", "Median 5", "Q3 7", "Max 9"):
            self.assertIn(caption, chart.accessibleDescription())
        filter_rows(chart.table, "7")
        self.assertIn("Median 7", chart.accessibleDescription())
        self.assertFalse(chart.grab().isNull())
