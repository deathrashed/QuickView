"""Sidebar pictures of a file: proportion bars, gauges and shapes beside the figures."""

import unittest

from PySide6.QtWidgets import QPlainTextEdit, QPushButton, QWidget

from qv.desktop import theme
from qv.documents import source_info
from qv.preview import action_ui
from qv.rendering.text import text_stats
from tests.preview import test_data_views, test_developer
from tests.support.qt import app

CODE = "# a\ndef go():\n    if True:\n        return 1\n\n" + "x = '" + "y" * 90 + "'\n"


class CodeVisuals(unittest.TestCase):
    setUp = test_developer.Preview.setUp
    open = test_developer.Preview.open
    frame = test_developer.Preview.frame

    def code(self):
        self.open("demo.py", CODE)
        doc = {"text": CODE}
        source_info.enrich(doc, "demo.py")
        doc["stats"] = text_stats(CODE.encode(), CODE) | {"comment_lines": 1}
        shell = self.frame(**doc)
        shell.window().show()
        app.processEvents()
        return shell

    def named(self, shell, name):
        return shell.inspector.findChild(QWidget, name)

    def test_line_mix_shows_code_comments_and_blank_lines_as_one_bar(self):
        bar = self.named(self.code(), "lineMix")
        self.assertEqual(bar.accessibleName(), "Code · 4, Comments · 1, Blank · 1")

    def test_longest_line_is_drawn_against_the_80_and_120_marks(self):
        gauge = self.named(self.code(), "lineGauge")
        self.assertEqual(gauge.accessibleName(), "Longest line 96 columns, marks at 80 and 120")
        self.assertEqual((gauge.value, gauge.marks), (96, (80, 120)))

    def test_the_scope_bar_takes_no_room_outside_a_function(self):
        shell = self.code()
        editor = next(e for e in shell.findChildren(QPlainTextEdit) if "def go" in e.toPlainText())
        editor.folds = {2: 4}
        editor.pin_scope([("function", "go", 2, 0)])
        app.processEvents()
        self.assertTrue(editor.scope.isHidden())
        self.assertEqual(editor.viewportMargins().top(), 0)

    def test_a_selected_sidebar_row_uses_the_soft_highlight(self):
        self.code()
        row = action_ui.FramedButton(objectName="inspItem", checkable=True, checked=True)
        row.resize(120, 24)
        edge = row.grab().toImage().pixelColor(60, 0)
        self.assertNotEqual(edge.name(), theme.AMBER.lower())


class TableVisuals(unittest.TestCase):
    setUp = test_data_views.DataViews.setUp
    preview = test_data_views.DataViews.preview

    def table(self):
        rows = "".join(f"item{i},{i * 7 % 101}\n" for i in range(60))
        shell = self.preview("sales.csv", "name,total\n" + rows)
        shell.window().show()
        app.processEvents()
        return shell

    def test_a_chosen_column_chip_is_tinted_once_like_a_chosen_tab(self):
        shell = self.table()
        chips = shell.inspector.findChildren(QPushButton, "typeChip")
        chips[1].click()
        app.processEvents()
        chips[1].setChecked(True)
        image = chips[1].grab().toImage()
        self.assertEqual(image.pixelColor(image.width() - 8, image.height() // 2).name(), shell.theme["tint"])

    def test_each_column_has_a_type_chip_that_goes_to_it(self):
        shell = self.table()
        chips = shell.inspector.findChildren(QPushButton, "typeChip")
        self.assertEqual([c.text() for c in chips], ["name · Text", "total · Integer"])
        chips[1].click()
        app.processEvents()
        self.assertEqual(shell.body().currentColumn(), 1)

    def test_a_number_column_shows_a_histogram_instead_of_a_list(self):
        shell = self.table()
        shell.body().setCurrentCell(0, 1)
        app.processEvents()
        chart = shell.inspector.findChild(QWidget, "histogram")
        self.assertEqual(sum(chart.counts), 60)
        self.assertIsNone(shell.inspector.findChild(QWidget, "distributionBars"))
