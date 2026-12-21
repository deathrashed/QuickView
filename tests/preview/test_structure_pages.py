"""Interaction checks for the formatted structure view."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit, QPushButton, QTreeWidget

from qv.desktop import theme
from qv.preview import build_inspector, structure_pages
from tests.support.qt import app


class StructurePage(unittest.TestCase):
    def render(self, name, text):
        self.window, self.jump = Mock(), Mock()
        shell = SimpleNamespace(theme=theme.breeze(app.palette()))
        report = build_inspector.analyze(name, text)
        report["facts"].append(("Private", "hidden"))
        page = structure_pages.page(self.window, shell, report, self.jump)
        self.addCleanup(page.deleteLater)
        page.resize(430, 360)
        page.show()
        app.processEvents()
        self.tree = page.findChild(QTreeWidget)
        self.search = page.findChild(QLineEdit)
        self.buttons = {b.accessibleName() or b.text(): b for b in page.findChildren(QPushButton)}
        self.assertLessEqual(page.minimumSizeHint().width(), 430)
        self.assertFalse(self.tree.findItems("*hidden*", Qt.MatchWildcard | Qt.MatchRecursive))

    def test_select_copy_and_jump_between_repeated_keys(self):
        self.render("app.ini", "[Dev]\ntoken=hidden\n[Live]\ntoken=hidden\n")
        live = self.tree.topLevelItem(1)
        self.assertEqual(live.text(0), "Live")
        self.tree.setCurrentItem(live.child(0))
        self.buttons["Copy Name"].click()
        self.window._copy_text.assert_called_once_with("token", "Name copied")
        self.buttons["Go to Line"].click()
        self.jump.assert_called_once_with(4)
        self.tree.setCurrentItem(live)
        QTest.keyClick(self.tree, Qt.Key_Return)
        self.jump.assert_called_with(3)

    def test_filter_reveals_matches_and_prevents_hidden_actions(self):
        self.render("Makefile", "CC := hidden\nall:\nclean:\n")
        self.buttons["Collapse All"].click()
        group = self.tree.topLevelItem(1)
        self.assertFalse(group.isExpanded())
        self.search.setText("CLEAN")
        self.assertTrue(group.isExpanded())
        self.assertTrue(group.child(0).isHidden())
        self.assertFalse(group.child(1).isHidden())
        self.tree.setCurrentItem(group.child(1))
        self.search.setText("missing")
        self.assertFalse(self.buttons["Copy Name"].isEnabled())
        self.assertFalse(self.buttons["Go to Line"].isEnabled())
        self.search.clear()
        self.buttons["Expand All"].click()
        self.assertFalse(group.child(0).isHidden())
        self.tree.setCurrentItem(group)
        self.assertFalse(self.buttons["Go to Line"].isEnabled())

    def test_activating_a_declaration_opens_source_without_running_it(self):
        self.render("db.sql", "-- note\nCREATE TABLE users (id int);\n")
        item = self.tree.findItems("users", Qt.MatchExactly | Qt.MatchRecursive)[0]
        self.tree.itemActivated.emit(item, 0)
        self.jump.assert_called_once_with(2)
        self.window._launch.assert_not_called()

    def test_collapsing_selected_row_leaves_no_hidden_copy_target(self):
        self.render("app.ini", "[Server]\ntoken=hidden\n")
        self.tree.setCurrentItem(self.tree.topLevelItem(0).child(0))
        self.buttons["Collapse All"].click()
        self.buttons["Copy Name"].click()
        self.window._copy_text.assert_not_called()

    def test_clipped_names_are_navigable_but_never_copied(self):
        self.render("file.resx", '<root><data name="' + 'X' * 500 + '"/></root>')
        self.tree.setCurrentItem(self.tree.topLevelItem(0).child(0))
        self.assertFalse(self.buttons["Copy Name"].isEnabled())
        self.buttons["Go to Line"].click()
        self.jump.assert_called_once_with(1)
