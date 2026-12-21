"""Package resource browsing in a QuickView window with a controlled worker."""

import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QPushButton, QTreeWidget

from tests.documents.test_template_packages import read
from tests.preview import test_data_views
from tests.support.qt import app


class PackageResources(unittest.TestCase):
    setUp = test_data_views.DataViews.setUp

    def test_nested_selection_filter_copy_and_user_initiated_member_preview(self):
        from qv.preview import package_resources

        path = self.root / "book.pages"
        path.touch()
        self.w.current_path = str(path)
        doc = read(
            ".pages",
            {
                "Index/Document.iwa": b"",
                "Data/Art/Leaf.png": b"example",
                "Data/Art/Other.jpg": b"",
                "Data/unsafe.sh": b"",
            },
        )
        widget = package_resources.page(self.w, self.w._shell, str(path), doc)
        self.addCleanup(widget.deleteLater)
        app.processEvents()
        tree = widget.findChild(QTreeWidget)
        search = widget.findChild(QLineEdit)
        buttons = {b.text(): b for b in widget.findChildren(QPushButton)}
        preview = buttons["Preview"]
        copy = buttons["Copy Path"]
        buttons["Collapse All"].click()
        folder = tree.findItems("Data", Qt.MatchExactly)[0]
        self.assertFalse(folder.isExpanded())
        tree.setCurrentItem(folder)
        self.assertFalse(copy.isEnabled())
        self.assertFalse(preview.isEnabled())
        search.setText("art/LEAF")
        self.assertTrue(folder.isExpanded())
        leaf = tree.findItems("Leaf.png", Qt.MatchRecursive)[0]
        self.assertTrue(leaf.parent().isExpanded())
        self.assertTrue(tree.findItems("Other.jpg", Qt.MatchRecursive)[0].isHidden())
        tree.setCurrentItem(leaf)
        self.assertIsNone(self.w._render_job)
        with patch.object(self.w, "_copy_text") as clipboard:
            copy.click()
            self.assertEqual(clipboard.call_args.args[0], "Data/Art/Leaf.png")
        search.setText("no matches")
        self.assertFalse(copy.isEnabled())
        self.assertFalse(preview.isEnabled())
        search.clear()
        buttons["Expand All"].click()
        tree.setCurrentItem(tree.findItems("unsafe.sh", Qt.MatchRecursive)[0])
        self.assertFalse(preview.isEnabled())
        self.assertTrue(copy.isEnabled())
        tree.setCurrentItem(leaf)
        preview.click()
        self.assertEqual(
            self.w._render_job.request,
            {"op": "member", "member": "Data/Art/Leaf.png", "name": path.name},
        )

    def test_back_restores_resource_tab_and_member_selection(self):
        from PySide6.QtWidgets import QWidget

        from qv.preview import package_resources, views

        path = str(self.root / "deck.key")
        self.w.current_path = path
        self.w._archive_return = (path, "Data/Art/icon.png")
        shell = self.w._make_shell(self.w._file_icon(path))
        tabs = views.PreviewTabs(self.w.theme)
        tabs.addTab(QWidget(), "Details")
        doc = read(".key", {"Index/Slide-1.iwa": b"", "Data/Art/icon.png": b""})
        widget = package_resources.page(self.w, shell, path, doc)
        tabs.addTab(widget, "Resources")
        shell.set_body(tabs)
        app.processEvents()
        self.assertIs(tabs.currentWidget(), widget)
        tree = widget.findChild(QTreeWidget)
        self.assertEqual(tree.currentItem().text(0), "icon.png")
        self.assertTrue(tree.currentItem().parent().isExpanded())
        self.assertIsNone(self.w._archive_return)
