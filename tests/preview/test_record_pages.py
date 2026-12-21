import csv
import io
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QLineEdit, QPushButton, QTextEdit, QTreeWidget

from qv.preview import extra_widgets, record_pages, views
from tests.preview import test_data_views
from tests.support.qt import app


class RecordPages(unittest.TestCase):
    setUp = test_data_views.DataViews.setUp

    def pages(self, kind, headers, rows):
        self.w.current_path = str(self.root / "sample.test")
        shell = self.w._make_shell(self.w._file_icon(self.w.current_path))
        self.shell = shell
        doc = {"kind": kind, "headers": headers.split(), "rows": rows}
        table = extra_widgets.body(self.w, shell, doc, {}, None)
        tabs = record_pages.attach(self.w, shell, doc, table)
        shell.set_body(tabs)
        self.assertIsInstance(tabs, views.PreviewTabs)
        self.assertIs(tabs.currentWidget(), table)
        self.search = shell.findChild(QLineEdit, "facetSearch")
        self.detail = tabs.findChild(QTextEdit)
        return tabs, table, tabs.findChild(QTreeWidget)

    def button(self, title):
        buttons = [b for b in self.shell.findChildren(QPushButton) if b.text() == title]
        self.assertEqual(len(buttons), 1, title)
        return buttons[0]

    def test_translation_drill_down_copy_and_filter(self):
        tabs, table, tree = self.pages(
            "XLIFF",
            "ID Source Target Status",
            [["1", "<img src='bad'>", "Hola", "final"], ["2", "Other", "", "new"]],
        )
        self.assertEqual(
            [tabs.tabText(i) for i in range(3)], ["Units", "Translation", "Status"]
        )
        tabs.setCurrentIndex(2)
        self.assertEqual(tree.topLevelItemCount(), 2)
        self.assertFalse(tree.topLevelItem(0).icon(0).isNull())
        self.assertTrue(tree.topLevelItem(0).isExpanded())
        tree.itemActivated.emit(tree.topLevelItem(1).child(0), 0)
        self.assertEqual((tabs.currentIndex(), table.currentRow()), (1, 1))
        self.button("Copy Source").click()
        self.assertEqual(app.clipboard().text(), "Other")
        self.assertFalse(self.button("Copy Target").isEnabled())
        self.button("Previous").click()
        self.assertIn("<img src='bad'>", self.detail.toPlainText())
        self.button("Copy Target").click()
        self.assertEqual(app.clipboard().text(), "Hola")
        self.search.setText("absent")
        self.assertFalse(self.button("Copy Source").isEnabled())
        self.assertFalse(self.button("Export CSV").isEnabled())
        self.assertNotIn("Hola", self.detail.toPlainText())

    def test_filtered_sorted_transaction_navigation_and_export(self):
        tabs, table, tree = self.pages(
            "OFX",
            "Date Type Name Amount Memo",
            [
                ["2025", "CREDIT", "Do not show", "1", ""],
                ["2026", "DEBIT", "B", "-8.00", " =unsafe"],
                ["2026", "DEBIT", "A", "-2.00", "@unsafe"],
            ],
        )
        self.shell.findChild(QComboBox, "facetGroup").setCurrentText("DEBIT")
        app.processEvents()
        table.sortItems(3, Qt.DescendingOrder)
        table.setCurrentCell(1, 0)
        tabs.setCurrentIndex(1)
        self.button("Next").click()
        self.assertIn("-8.00", self.detail.toPlainText())
        self.assertFalse(self.button("Next").isEnabled())
        tabs.setCurrentIndex(2)
        self.assertEqual(tree.topLevelItemCount(), 1)
        self.assertEqual(tree.topLevelItem(0).childCount(), 2)
        with patch("qv.preview.file_tools.save_copy") as save:
            self.button("Export CSV").click()
        data = save.call_args.args[-1].decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(data)))
        self.assertEqual(
            [r[2:] for r in rows[1:]],
            [["A", "-2.00", "'@unsafe"], ["B", "-8.00", "' =unsafe"]],
        )

    def test_feeds_respect_search_and_preserve_single_link_action(self):
        tabs, table, tree = self.pages(
            "RSS",
            "Title Date Author Link",
            [
                ["One", "", "Lee", "a"],
                ["Other", "", "Alex", "b"],
                ["Two", "", "Lee", "c"],
            ],
        )
        tabs.setCurrentIndex(2)
        self.search.setText("Lee")
        self.assertEqual(tree.topLevelItemCount(), 1)
        self.assertEqual(tree.topLevelItem(0).text(0), "Lee")
        table.cellDoubleClicked.emit(0, 0)
        self.assertEqual(tabs.currentIndex(), 1)
        self.button("Next").click()
        self.button("Copy Link").click()
        self.assertEqual(app.clipboard().text(), "c")

    def test_notes_are_listed_under_each_tag(self):
        tabs, _, tree = self.pages(
            "Evernote",
            "Title Created Updated Tags Attachments",
            [["First", "", "", "Travel, Work", "1"], ["Second", "", "", "Travel", "0"]],
        )
        tabs.setCurrentIndex(2)
        self.assertEqual([tree.topLevelItem(i).childCount() for i in range(2)], [2, 1])
        self.button("Copy Tags").click()
        self.assertEqual(app.clipboard().text(), "Travel, Work")

    def test_detail_reader_uses_the_same_surface_as_the_preview(self):
        tabs, _, _ = self.pages(
            "RSS", "Title Date Author Link", [["Sample", "", "", ""]]
        )
        tabs.setCurrentIndex(1)
        self.detail.ensurePolished()
        self.assertEqual(
            self.detail.palette().base().color().name(), self.shell.theme["bg"]
        )
        self.assertEqual(
            self.detail.palette().text().color().name(), self.shell.theme["text"]
        )

    def test_outlines_disable_clipped_website_actions(self):
        tabs, _, tree = self.pages(
            "OPML", "Title Level Feed Website", [["News", "1", "feed", "site…"]]
        )
        self.assertFalse(self.button("Copy Website").isEnabled())
        self.assertTrue(self.button("Copy Feed URL").isEnabled())
        tabs.setCurrentIndex(2)
        self.assertEqual(tree.topLevelItem(0).child(0).text(0), "News")
