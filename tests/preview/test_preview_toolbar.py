"""Buttons that act on a preview sit on the preview; the header describes the file."""

import unittest

from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from qv.documents import source_info
from qv.preview import views
from tests.preview import test_developer
from tests.support.qt import app


def buttons(widget):
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    return [b.accessibleName() or b.text() for b in widget.findChildren(QPushButton)]


class Toolbar(unittest.TestCase):
    setUp = test_developer.Preview.setUp
    open = test_developer.Preview.open
    frame = test_developer.Preview.frame

    def code(self):
        text = "import os\ndef go():\n    pass\n"
        self.open("demo.py", text)
        doc = {"text": text}
        source_info.enrich(doc, "demo.py")
        return self.frame(**doc)

    def shown(self, shell, size=(1150, 760)):
        shell.window().show()
        self.w.panel.setFixedSize(*size)
        for _ in range(3):
            app.processEvents()
        shell.tools.duration = 0  # no waiting for the panel to pour
        return shell.tools

    def test_buttons_sit_in_the_header_left_of_the_view_switch(self):
        self.open("demo.py", "x")
        shell = self.w._make_shell(self.w._file_icon("demo.py"), ("Formatted", "Source"), "Formatted")
        shell.set_body(views.QWidget())
        shell.bar.add_button("Go", "Go")
        tools = self.shown(shell)
        self.assertTrue(shell.bar.isAncestorOf(tools))
        right = tools.mapTo(shell.bar, tools.rect().topRight()).x()
        self.assertLess(right, shell.segmented.geometry().left())
        body = shell.body()
        self.assertEqual(body.mapTo(shell, body.rect().topLeft()).y(), shell.bar.geometry().bottom() + 1)
        self.assertEqual(body.height(), shell._body.geometry().height())  # nothing is held back for buttons

    def test_one_panel_names_the_tool_under_the_pointer_and_follows_it(self):
        shell = self.crowded()
        tools = shell.tools
        first, second = tools.actions_by_label["Format Code"], tools.actions_by_label["Compare Formatting"]
        QApplication.sendEvent(first, QEvent(QEvent.Enter))
        app.processEvents()
        panel = tools.panel
        self.assertEqual(panel.findChild(views.QLabel).text(), "Format Code")
        self.assertGreaterEqual(panel.geometry().top(), tools.mapTo(shell, tools.rect().bottomLeft()).y() - 2)
        was = panel.geometry().center().x()
        QApplication.sendEvent(second, QEvent(QEvent.Enter))
        app.processEvents()
        self.assertIs(tools.panel, panel)
        self.assertEqual(panel.findChild(views.QLabel).text(), "Compare Formatting")
        self.assertNotEqual(panel.geometry().center().x(), was)
        QApplication.sendEvent(tools, QEvent(QEvent.Leave))
        app.processEvents()
        self.assertTrue(panel.isHidden())

    def test_a_tool_with_a_menu_pours_its_choices_and_escape_or_a_second_click_closes(self):
        shell = self.code()
        tools, chosen = self.shown(shell), []
        button = views.QPushButton("Send")
        menu = views.QMenu(button)
        menu.addAction("By Mail", lambda: chosen.append("mail"))
        button.setMenu(menu)
        tools.add(button)
        app.processEvents()
        QTest.mouseClick(button, Qt.LeftButton)
        app.processEvents()
        row = next(b for b in tools.panel.findChildren(QPushButton) if b.text() == "By Mail")
        row.click()
        app.processEvents()
        self.assertEqual(chosen, ["mail"])
        self.assertTrue(tools.panel.isHidden())
        QTest.mouseClick(button, Qt.LeftButton)
        app.processEvents()
        self.assertFalse(tools.panel.isHidden())
        QTest.mouseClick(button, Qt.LeftButton)
        app.processEvents()
        self.assertTrue(tools.panel.isHidden())
        QTest.mouseClick(button, Qt.LeftButton)
        QTest.keyClick(tools.panel, Qt.Key_Escape)
        app.processEvents()
        self.assertTrue(tools.panel.isHidden())

    def test_content_actions_appear_once_on_the_preview_not_in_the_sidebar(self):
        shell = self.code()
        for _ in range(2):  # a sidebar rebuild must not stack duplicates
            shell.inspector.clear()
            shell.inspector.file_actions([("Format Code", lambda: None), ("Copy Path", lambda: None)])
        self.assertEqual(buttons(shell.tools).count("Format Code"), 1)
        self.assertNotIn("Format Code", buttons(shell.inspector))
        self.assertIn("Copy Path", buttons(shell.inspector))
        shell.inspector.clear()
        self.assertNotIn("Format Code", buttons(shell.tools))

    def test_an_empty_toolbar_takes_no_room(self):
        self.open("demo.py", "x")
        shell = self.w._make_shell(self.w._file_icon("demo.py"), ("Formatted", "Source"), "Formatted")
        self.assertIn("Formatted", buttons(shell.bar))
        self.assertTrue(shell.tools.isHidden())
        button = shell.bar.add_button("Go", "Go")
        self.assertFalse(shell.tools.isHidden())
        button.hide()
        app.processEvents()
        self.assertTrue(shell.tools.isHidden())

    def crowded(self):
        shell = self.code()
        shell.inspector.file_actions([("Format Code", lambda: None), ("Compare Formatting", lambda: None)])
        self.shown(shell, (1500, 700))  # room for every name
        return shell

    def test_buttons_are_icons_by_default_and_names_when_asked(self):
        shell = self.crowded()
        button = shell.tools.actions_by_label["Format Code"]
        self.assertEqual(button.text(), "Format Code")
        self.assertLessEqual(button.width(), 32)
        self.assertTrue(button.toolTip())
        shell.tools.labels = "both"
        shell.tools.sync()
        app.processEvents()
        self.assertGreater(button.width(), button.fontMetrics().horizontalAdvance("Format Code") + 15)

    def test_buttons_that_do_not_fit_move_into_a_menu(self):
        shell = self.crowded()
        everything = [b for b in shell.tools.items if not b.isHidden()]
        shell.tools.setFixedWidth(180)
        app.processEvents()
        tiles = shell.tools.fill_panel().findChildren(views.QToolButton)
        self.assertTrue(shell.tools.more.isVisible())
        shown = [w for w in everything if w.isVisibleTo(shell)]
        self.assertEqual(len(shown) + len(tiles), len(everything))
        for widget in shown:
            self.assertLessEqual(widget.geometry().right(), shell.tools.width())
        self.assertIn("Compare Formatting", [t.accessibleName() for t in tiles])
        self.assertTrue(all(not t.icon().isNull() for t in tiles))
        shell.tools.setFixedWidth(900)
        app.processEvents()
        self.assertFalse(shell.tools.more.isVisible())
        self.assertTrue(all(w.isVisibleTo(shell) for w in everything))

    def test_every_view_tab_shows_its_icon_and_name(self):
        self.open("demo.py", "x")
        shell = self.w._make_shell(self.w._file_icon("demo.py"), ("Formatted", "Source"), "Formatted")
        shell.window().show()
        for current in ("Formatted", "Source"):
            shell.set_mode(current)
            app.processEvents()
            for tab in shell.segmented.findChildren(QPushButton):
                self.assertFalse(tab.icon().isNull(), tab.text())
                self.assertGreater(tab.width(), 60, tab.text())

    def test_every_named_view_has_an_icon(self):
        names = {"Image", "Source", "Layers", "Histogram", "EXIF", "Pages", "Grid", "Tree", "Table", "Chart",
                 "Formatted", "Treemap", "Sunburst", "List", "Flat List", "Text", "Hex", "Details", "Canvas",
                 "Overview", "Structure", "Play"}
        self.assertEqual(names - set(views.MODE_ICONS), set())

    def test_a_narrow_header_keeps_run_script_and_the_menu_whole(self):
        shell = self.code()
        shell.window().show()
        app.processEvents()
        tools = shell.tools
        # Header stats give way before Run Script does.
        self.assertGreater(tools.minimumSizeHint().width(), 100)
        tools.setFixedWidth(90)  # no room even for Run Script
        app.processEvents()
        self.assertTrue(tools.more.isVisible())
        self.assertLessEqual(tools.more.geometry().right(), tools.width())
        for widget in tools.items:
            if widget.isVisibleTo(shell):
                self.assertLessEqual(widget.geometry().right(), tools.width())
        self.assertIn("Run Script", [t.text() for t in tools.fill_panel().findChildren(views.QToolButton)])

    def test_buttons_named_by_their_first_word_also_get_an_icon(self):
        shell = self.code()
        button = views.QPushButton("Edit Image")
        shell.window().show()
        self.w.panel.setFixedSize(1500, 700)  # nothing waits in the menu
        shell.bar.tools.add(button)
        button.setFixedWidth(88)  # sized for its words, after joining, like Edit Image
        app.processEvents()
        self.assertEqual(shell.tools._look(button)[1], "")
        self.assertEqual(button.width(), 30)

    def test_run_script_and_the_header_stats_fit_a_narrow_window(self):
        self.open("demo.py", "x")
        shell = self.w._make_shell(self.w._file_icon("demo.py"), ("Formatted", "Source"), "Formatted")
        shell.bar.set_stats([("Language", "Python"), ("Lines", "9"), ("Encoding", "ASCII"),
                             ("Line Endings", "LF"), ("Size", "108 bytes")])
        run = views.QPushButton("Run Script")
        shell.bar.tools.add(run)
        for name in ("Edit Inline", "Format Code", "Compare Formatting", "Copy Contents"):
            shell.bar.tools.add(views.QPushButton(name))
        shell.window().show()
        for size in ((1150, 760), (640, 560)):
            self.w.panel.setFixedSize(*size)
            for _ in range(4):
                app.processEvents()
        self.assertIs(run.parentWidget(), shell.tools.pill)
        for holder, *_ in shell.bar._stats:
            if holder.isVisibleTo(shell):
                self.assertGreaterEqual(holder.width(), holder.minimumSizeHint().width())

    def test_a_switched_on_button_is_tinted_with_the_accent_not_grey(self):
        shell = self.code()
        shell.window().show()
        app.processEvents()
        button = shell.side_btn
        self.assertTrue(button.isChecked())
        colour = button.grab().toImage().pixelColor(4, button.height() // 2)
        self.assertEqual(colour.name(), shell.theme["tint"])
        self.assertNotEqual(shell.theme["tint"], shell.theme["btn_hover"])


class Look(Toolbar):
    """One button style and one corner radius, shared with the sidebar."""

    def test_icons_sit_in_the_middle_of_their_buttons(self):
        shell = self.code()
        tools = self.shown(shell)
        button = tools.actions_by_label["Copy Contents"]
        image = button.grab().toImage()
        background = image.pixelColor(4, image.height() // 2)
        lit = [x for x in range(3, image.width() - 3) for y in range(3, image.height() - 3)
               if abs(image.pixelColor(x, y).lightness() - background.lightness()) > 40]
        self.assertLessEqual(abs((min(lit) + max(lit)) / 2 - (image.width() - 1) / 2), 1.5, (min(lit), max(lit)))

    def test_run_script_wears_the_soft_highlight_not_a_solid_fill(self):
        shell = self.code()
        self.shown(shell)
        run = next(b for b in shell.tools.findChildren(QPushButton) if b.text() == "Run Script")
        image = run.grab().toImage()
        self.assertLess(image.pixelColor(8, image.height() // 2).lightness(), 90)

    def test_toolbar_panel_and_notices_share_the_sidebar_radius(self):
        shell = self.code()
        tools = self.shown(shell)
        radius = shell.theme["radius_btn"]
        self.assertIn(f"border-radius: {radius}", tools.pill.styleSheet())
        self.w.notify("Path copied")
        self.assertIn(f"border-radius: {radius}", self.w.toast.styleSheet())
        for rule in ("#inspAction, #addCue", "#typeChip", "#toolRow", "#toolPanel QToolButton", "#seg QPushButton {",
                     "#barBtn {"):
            body = shell.styleSheet().partition(rule)[2].partition("}")[0]
            self.assertIn(f"border-radius: {radius}", body, rule)


class Sidebar(unittest.TestCase):
    setUp = test_developer.Preview.setUp
    open = test_developer.Preview.open
    frame = test_developer.Preview.frame
    code = Toolbar.code

    def test_open_with_looks_like_the_other_sidebar_buttons(self):
        shell = self.code()
        shell.window().show()
        app.processEvents()
        row = {b.text().strip(): b for b in shell.inspector.findChildren(QPushButton, "inspAction")}
        colours = {row[name].grab().toImage().pixelColor(6, 6).name() for name in ("Open With", next(n for n in row if n != "Open With" and row[n].isEnabled()))}
        self.assertEqual(len(colours), 1, (sorted(row), colours))

    def test_run_script_is_painted_like_the_other_header_buttons(self):
        shell = self.code()
        run = next(b for b in shell.tools.findChildren(QPushButton) if b.text() == "Run Script")
        self.assertEqual(run.styleSheet(), "")

    def test_a_shortcut_label_survives_its_menu_going_away(self):
        from PySide6.QtGui import QAction, QKeySequence
        from PySide6.QtWidgets import QWidget
        from qv.desktop import keycaps

        parent = QWidget()
        self.addCleanup(parent.deleteLater)
        keycaps.Keycaps(parent, QKeySequence("Ctrl+K"), QAction(parent))
