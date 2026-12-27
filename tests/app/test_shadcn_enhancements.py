"""Exercise preview chrome through the same actions and widgets as the user."""

import json
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QPushButton

from qv.app import window as q
from qv.preview import views
from qv.preview.dialogs import ShortcutSheet
from qv.preview.quick_actions import ActionSearch
from tests.preview import test_data_views
from tests.support.qt import app


class PreviewChrome(TestCase):
    setUp, preview = test_data_views.DataViews.setUp, test_data_views.DataViews.preview

    def code(self, **info):
        path = self.root / "example.py"
        path.write_text("Hello hello\nhello2")
        self.w.show_files([str(path)])
        self.w._render_job.frame(json.dumps(dict(text=path.read_text(), lexer="Python", **info)).encode())
        app.processEvents()
        return self.w._shell

    def menu(self):
        opened = []

        def inspect():
            menu = app.activePopupWidget()
            opened.append(menu)
            menu.close()

        q.QTimer.singleShot(0, inspect)
        self.w.show_options_menu()
        return opened[0]

    def actions(self, menu):
        return {a.text(): a for a in menu.actions() if a.isVisible() and not a.isSeparator()}

    def test_command_search_and_recent_actions(self):
        self.code()
        dialog = ActionSearch(self.w)
        dialog.open()
        app.processEvents()
        self.addCleanup(dialog.close)
        self.assertIn(dialog.search.height(), range(30, 33))
        self.assertEqual(dialog.layout().contentsMargins().left(), 0)
        dialog.search.setText("fstuffzzz")
        self.assertIsInstance(dialog.empty, views.EmptyState)
        self.assertTrue(dialog.empty.isVisible())
        self.assertIn("No matching actions", [l.text() for l in dialog.empty.findChildren(QLabel)])
        dialog.search.setText("flscrn")
        self.assertEqual(dialog.results.currentItem().text(), "Fullscreen")
        dialog.search.setText("find")
        item = dialog.results.currentItem()
        self.assertEqual(item.text(), "Find")
        self.assertEqual([l.text() for l in dialog.results.itemWidget(item).findChildren(QLabel, "keycap")],
                         self.w._keys["find_key"].key().toString().split("+"))
        QTest.keyClick(dialog.search, Qt.Key_Return)
        self.assertTrue(self.w._find_input.hasFocus() or self.w._find_bar.isVisible())
        again = ActionSearch(self.w)
        labels = [again.results.item(i).text() for i in range(again.results.count())]
        self.assertEqual(labels[:2], ["Recent", "Find"])
        self.assertEqual(labels.count("Find"), 1)

    def test_recent_commands_move_to_front_and_only_run_on_current_selection(self):
        self.code()
        called = []
        names = ("Alpha", "Bravo", "Charlie", "Delta")
        commands = [(label, lambda name=label: called.append(name)) for label in names]
        with patch.object(self.w, "_file_actions", return_value=[commands]):
            for name in (*names, "Bravo"):
                dialog = ActionSearch(self.w)
                dialog.search.setText(name)
                dialog.run_selected()
            dialog = ActionSearch(self.w)
            self.assertEqual([dialog.results.item(i).text() for i in range(5)],
                             ["Recent", "Bravo", "Delta", "Charlie", "File"])
            self.w.current_path = str(self.root / "other.py")
            dialog.run_selected()
            self.assertEqual(called, [*names, "Bravo"])

    def test_options_groups_and_appearance_preserve_preview(self):
        shell = self.code()
        self.addCleanup(q.apply_settings, q.SETTINGS.copy())
        self.enterContext(patch.object(q.config, "CONFIG_FILE", str(self.root / "settings.ini")))
        menu = self.menu()
        actions = self.actions(menu)
        self.assertLessEqual(len(actions), 12)
        self.assertLess(menu.sizeHint().height(), 480)
        self.assertTrue({"Find…", "Go To", "Open", "Open With", "Keyboard Shortcuts"} <= actions.keys())
        self.assertIn("Copy Path", self.actions(actions["Copy"].menu()))
        self.assertTrue({"Pin Window", "Fullscreen", "Reload"} <= self.actions(actions["View"].menu()).keys())
        self.assertTrue({"Edit Inline", "Format Code", "Compare Formatting", "Open As"} <=
                        self.actions(actions["Developer"].menu()).keys())
        appearance = self.actions(actions["Appearance"].menu())
        self.assertFalse(appearance["Quick View Dark"].icon().isNull())
        appearance["Follow System"].trigger()
        self.assertEqual(self.w.theme_name, "breeze")
        self.assertEqual(shell.theme, self.w.theme)
        appearance["Compact"].trigger()
        self.assertEqual(shell.inspector._lay.spacing(), 3)
        self.actions(appearance["Inspector Width"].menu())["Wide"].trigger()
        self.assertGreater(shell.side_width, 344)
        appearance["Quick View Dark"].trigger()
        self.assertEqual(self.w.theme_name, "quicklook")
        self.assertEqual(shell.theme, self.w.theme)
        saved = q.config.load(q.config.CONFIG_FILE)
        self.assertEqual((saved["density"], saved["sidebar_width"]), ("compact", shell.side_width))
        self.assertIs(self.w._shell, shell)
        self.assertTrue(self.w.isVisible())

    def test_find_height_match_count_case_and_regex(self):
        self.code()
        self.assertFalse(self.w.titlebar.open_btn.hasFocus())
        self.w.open_find()
        app.processEvents()
        bar = self.w._find_bar
        field = self.w._find_input
        self.assertEqual(field.height(), 26)
        buttons = {b.text() or b.accessibleName(): b for b in bar.findChildren(QPushButton)}
        for name in ("Aa", ".*", "Previous Match", "Next Match", "Close Find"):
            self.assertEqual(buttons[name].height(), 26)
        count = bar.findChild(QLabel, "findCount")
        field.setText("hello")
        self.assertEqual(count.text(), "1 / 3")
        buttons["Next Match"].click()
        self.assertEqual(count.text(), "2 / 3")
        buttons["Aa"].click()
        self.assertEqual(count.text(), "1 / 2")
        field.setText(r"hello\d")
        self.assertTrue(field.property("empty"))
        buttons[".*"].click()
        self.assertEqual(count.text(), "1 / 1")
        self.assertFalse(field.property("empty"))
        self.assertEqual(self.w._code_view.textCursor().selectedText(), "hello2")
        field.setText("[")
        self.assertTrue(field.property("empty"))
        field.setText("^")
        self.assertFalse(self.w._find_hits)
        field.clear()
        self.assertFalse(field.property("empty"))

    def test_find_filters_table_cells(self):
        shell = self.preview("example.csv", "name,amount\nHello,2\nhello,3\n")
        self.w.open_find()
        self.w._find_input.setText("^hello$")
        for name, count in ((".*", "1 / 2"), ("Aa", "1 / 1")):
            next(b for b in self.w._find_bar.findChildren(QPushButton) if b.text() == name).click()
            self.assertEqual(self.w._find_label.text(), count)
        self.assertEqual(shell.body().currentRow(), 1)

    def test_shortcuts_are_contextual_and_question_mark_is_typeable(self):
        self.code()
        for sequence in ("?", "Ctrl+/"):
            QTest.keySequence(self.w, q.QKeySequence(sequence))
            app.processEvents()
            sheet = app.activeModalWidget()
            self.assertIsInstance(sheet, ShortcutSheet)
            labels = [l.text() for l in sheet.findChildren(QLabel)]
            self.assertIn("Find", labels)
            self.assertIn("Go To", labels)
            sheet.reject()
            self.w.activateWindow()
            app.processEvents()
        self.w.open_find()
        QTest.keyClicks(self.w._find_input, "?")
        self.assertEqual(self.w._find_input.text(), "?")
        self.assertIsNone(app.activeModalWidget())

    def test_interactive_toast_clears_old_action(self):
        self.code()
        calls = []
        toast = self.w.toast
        toast.show_message("Saved", action=("Undo", lambda: calls.append("undo")))
        self.w.notify("Copied", tone="info", action=("Reveal", lambda: calls.append("reveal")))
        button = next(b for b in toast.findChildren(QPushButton) if b.isVisible())
        self.assertEqual(button.text(), "Reveal")
        self.assertTrue(toast.rect().contains(button.geometry()))
        self.assertFalse(toast.testAttribute(Qt.WA_TransparentForMouseEvents))
        QTest.mouseClick(button, Qt.LeftButton)
        self.assertEqual(calls, ["reveal"])
        self.assertTrue(toast.isHidden())
        self.w.notify("Done")
        self.assertTrue(toast.testAttribute(Qt.WA_TransparentForMouseEvents))
        self.assertFalse(any(b.isVisible() for b in toast.findChildren(QPushButton)))

    def test_column_badges_and_info_banner(self):
        shell = self.preview("example.csv", "name,amount\na,2\nb,\nc,4\nd,5\n")
        shell.banner.show_message("Values hidden")
        self.assertEqual(shell.banner.property("kind"), "info")
        self.assertEqual(shell.banner.dismiss.property("variant"), "ghost")
        self.assertFalse(shell.banner.dismiss.icon().isNull())
        shell.banner.dismiss.click()
        self.assertTrue(shell.banner.isHidden())
        chips = shell.inspector.findChildren(QPushButton, "typeChip")
        badges = [b.findChild(views.Badge) for b in chips]
        self.assertEqual([b.text() for b in badges], ["Text", "Integer · 1 null"])
        chips[1].click()
        self.assertEqual(shell.body().currentColumn(), 1)
        app.processEvents()
        trend = shell.inspector.findChild(q.QWidget, "columnTrend")
        self.assertGreaterEqual(trend.height(), 24)

    def test_copy_file_offers_reveal(self):
        self.addCleanup(app.clipboard().clear)
        self.code()
        self.w._copy_file(self.w.current_path)
        reveal = next(b for b in self.w.toast.findChildren(QPushButton) if b.isVisible())
        self.assertEqual(reveal.text(), "Reveal")
        with patch.object(self.w, "_show_location") as show:
            reveal.click()
            show.assert_called_once_with(self.w.current_path)

    def test_log_controls(self):
        shell = self.code(log_page=dict(start=0, end=10, size=10, errors=[1], counts={"Errors": 1}))
        buttons = shell.inspector.findChildren(QPushButton)
        errors = [b for b in buttons if b.text() in ("Previous Error", "Next Error")]
        self.assertEqual(len(errors), 2)
        for b in errors:
            self.assertEqual(b.property("variant"), "outline")
            self.assertFalse(b.property("emphasis"))
        for pill in shell.inspector.findChildren(QPushButton, "logLevel"):
            self.assertIn(pill.height(), range(24, 29))
            self.assertNotIn("\n", pill.text())
