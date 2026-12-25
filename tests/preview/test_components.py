"""Shared controls in real preview layouts."""

import unittest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QMenu, QPushButton, QToolButton

from qv.desktop import theme
from qv.documents.project_view import git_tabs
from qv.preview import views
from tests.support.qt import app


class Selectors(unittest.TestCase):
    def test_wide_view_group_and_compact_picker_share_available_modes(self):
        modes = ("Grid", "List", "Tree", "Treemap", "Sunburst", "Icicle", "Masonry", "Filmstrip")
        shell = views.Shell(theme.QUICKLOOK, "folder", modes, "List")
        self.addCleanup(shell.deleteLater)
        self.addCleanup(shell.close)
        shell.resize(1380, 560)
        shell.show()
        app.processEvents()
        selector = shell.segmented
        self.assertFalse(selector.picker.isVisible())
        buttons = selector.findChildren(QPushButton)
        self.assertTrue(all(b.isVisible() for b in buttons))
        shell.set_mode_enabled("Filmstrip", False)
        shell.set_mode_visible("Masonry", False)
        buttons[1].setFocus(Qt.TabFocusReason)
        QTest.keyClick(buttons[1], Qt.Key_End)
        self.assertEqual(shell.current_mode, "Icicle")
        shell.resize(260, 560)  # too narrow even for icon tabs
        app.processEvents()
        self.assertTrue(selector.picker.isVisible())
        self.assertEqual(selector.picker.currentText(), "Icicle")
        self.assertEqual(selector.picker.findText("Filmstrip"), -1)
        shell.resize(1380, 560)
        app.processEvents()
        self.assertTrue(buttons[5].isChecked())
        QTest.keyClick(buttons[5], Qt.Key_Home)
        self.assertEqual(shell.current_mode, "Grid")

    def test_git_overflow_keeps_selected_page_visible(self):
        tabs = git_tabs(theme.QUICKLOOK)
        self.addCleanup(tabs.deleteLater)
        self.addCleanup(tabs.close)
        names = ["Overview", "Changes", "History", "README", "Documentation", "Install"]
        for name in names:
            tabs.addTab(QLabel(name), name)
        tabs.resize(270, 240)
        tabs.show()
        app.processEvents()
        bar = tabs.tabBar()
        self.assertFalse(tabs.usesScrollButtons())
        self.assertTrue(tabs.picker.isVisible())
        menu = tabs.picker.menu()
        menu.aboutToShow.emit()
        self.assertEqual([a.text() for a in menu.actions()],
                         [n for i, n in enumerate(names) if not tabs.isTabVisible(i)])
        menu.actions()[-2].trigger()
        app.processEvents()
        self.assertEqual(tabs.currentWidget().text(), "Documentation")
        self.assertTrue(tabs.isTabVisible(4))
        self.assertLess(bar.tabRect(4).right(), tabs.picker.x())
        QTest.keyClick(bar, Qt.Key_Right)
        self.assertEqual(tabs.currentIndex(), 5)
        QTest.keyClick(bar, Qt.Key_Home)
        self.assertEqual(tabs.currentIndex(), 0)
        tabs.resize(1100, 240)
        app.processEvents()
        self.assertFalse(tabs.picker.isVisible())
        self.assertTrue(all(tabs.isTabVisible(i) for i in range(len(names))))

    def test_tab_jump_menu_and_keyboard_skip_unavailable_pages(self):
        tabs = views.PreviewTabs(theme.QUICKLOOK)
        self.addCleanup(tabs.deleteLater)
        self.addCleanup(tabs.close)
        for name in ("Log", "Changes", "Blame", "History", "Files", "Branches"):
            tabs.addTab(QLabel(name), name)
        tabs.setTabEnabled(4, False)
        tabs.setTabVisible(5, False)
        tabs.resize(255, 240)
        tabs.show()
        app.processEvents()
        chooser = tabs.findChild(QToolButton, "tabPicker")
        self.assertIsNotNone(chooser)
        self.assertTrue(chooser.isVisible())
        menu = chooser.menu()
        menu.aboutToShow.emit()
        self.assertEqual([a.text() for a in menu.actions()], ["Log", "Changes", "Blame", "History"])
        self.assertTrue(menu.actions()[0].isChecked())
        menu.actions()[2].trigger()
        self.assertEqual(tabs.currentIndex(), 2)
        tabs.tabBar().setFocus(Qt.TabFocusReason)
        QTest.keyClick(tabs.tabBar(), Qt.Key_End)
        self.assertEqual(tabs.currentIndex(), 3)
        QTest.keyClick(tabs.tabBar(), Qt.Key_Home)
        self.assertEqual(tabs.currentIndex(), 0)
        tabs.resize(1000, 240)
        app.processEvents()
        self.assertFalse(chooser.isVisible())


class Feedback(unittest.TestCase):
    def test_breakdown_uses_action_size_and_dropdowns_share_a_row(self):
        inspector = self.shell().inspector
        inspector.section("Breakdown")
        inspector.kv("Empty Files", "3")
        inspector.items([(None, "Readme.md", "2 kB", None)])
        names = ["Copy Listing", "Create Archive", "Find Duplicates", "Copy File",
                 "Create Symlink…", "Show Location", "Terminal"]
        inspector.section("Actions")
        inspector.file_actions([("Open With", None), *((name, lambda: None) for name in names)],
                               QMenu, groups={"Open With":0, **{name:1 for name in names}})
        QTest.qWait(20)
        buttons = {b.text(): b for b in inspector.findChildren(QPushButton, "inspAction")}
        first, second = buttons["Open With"], buttons["More Actions"]
        self.assertEqual(first.y(), second.y())
        self.assertGreater(second.x(), first.x())
        for role in ("inspKey", "inspVal"):
            for label in inspector.findChildren(QLabel, role):
                self.assertEqual(label.font().pixelSize(), first.font().pixelSize())
        inspector.setFixedWidth(208)
        QTest.qWait(20)
        self.assertGreater(second.y(), first.y())
        self.assertLess(second.y(), buttons["Copy Listing"].y())

    def shell(self):
        shell = views.Shell(theme.QUICKLOOK, "folder")
        self.addCleanup(shell.deleteLater)
        self.addCleanup(shell.close)
        shell.resize(760, 560)
        shell.show()
        return shell

    def test_sidebar_meters_are_thin_but_the_whole_strip_is_clickable(self):
        inspector = self.shell().inspector
        selected = []
        inspector.section("Contents")
        inspector.stack([("Audio", 8, "8 MB", theme.AMBER), ("Images", 2, "2 MB", theme.ORANGE)],
                        on_select=selected.append)
        inspector.section("File Types")
        row, meter = inspector.meter_row(".m4a", "8 MB", 1, colour=theme.AMBER)
        inspector._add(row)
        inspector.section("Breakdown")
        inspector.stack([("Over 30 Days", 2, "2", theme.AMBER)])
        app.processEvents()
        strips = inspector.findChildren(views.StackBar)
        self.assertEqual(len(strips), 2)
        for bar in [meter, *strips]:
            image = bar.grab().toImage()
            thickness = sum(image.pixelColor(image.width() // 2, y).name() == theme.AMBER
                            for y in range(image.height()))
            self.assertEqual(thickness, round(4 * image.devicePixelRatio()))
        self.assertGreaterEqual(strips[0].height(), 12)
        QTest.mouseClick(strips[0], Qt.LeftButton, pos=QPoint(4, 1))
        self.assertEqual(selected, ["Audio"])

    def test_breakdown_and_nested_rankings_have_distinct_warm_icons(self):
        inspector = self.shell().inspector
        inspector.section("Breakdown")
        with inspector.subsection("Largest"):
            inspector.kv("File", "demo")
        inspector.section("Properties")
        app.processEvents()
        heads = {b.accessibleName(): b for b in inspector.findChildren(QPushButton, "inspHead")}
        for title, colour in (("Breakdown", theme.ORANGE), ("Largest", theme.BLAZE),
                              ("Properties", theme.QUICKLOOK["text_soft"])):
            icon = heads[title].icon().pixmap(16).toImage()
            expected = theme.icon(views.SECTION_ICONS[title], colour).pixmap(16).toImage()
            self.assertEqual(icon, expected, title)

    def test_expanding_a_long_inspector_reserves_space_before_the_next_paint(self):
        inspector = self.shell().inspector
        app.processEvents()
        inspector.section("Contents")
        inspector.items([(None, str(i), "1 MB", lambda: None) for i in range(40)])
        app.processEvents()
        inspector.widget().layout().activate()
        self.assertGreaterEqual(inspector.widget().height(), inspector.widget().minimumSizeHint().height())

    def test_sidebar_actions_pair_only_within_their_group_and_reflow_when_narrow(self):
        shell = self.shell()
        groups = {"Open With": 0, "Copy File": 1, "Copy Path": 1, "Export PDF": 2}
        actions = [(name, (lambda: None) if group else None) for name, group in groups.items()]
        buttons = shell.inspector.file_actions(actions, QMenu, groups=groups)
        app.processEvents()
        outer, left, right, last = [b.geometry() for b in buttons.values()]
        self.assertEqual(left.top(), right.top())
        self.assertGreater(right.left(), left.right())
        self.assertEqual(outer.width(), last.width())
        self.assertGreater(outer.width(), left.width())
        self.assertGreater(last.top(), right.bottom())
        shell.inspector.setFixedWidth(192)
        app.processEvents()
        self.assertGreater(buttons["Copy Path"].y(), buttons["Copy File"].y())

    def test_long_commands_and_the_more_actions_popup_use_the_full_width(self):
        shell = self.shell()
        actions = [(name, lambda: None) for name in
                   ("Commit & Push Main", "Refresh", "Sync", "Copy", "Push", "Pull", "Merge")]
        buttons = shell.inspector.file_actions(actions)
        app.processEvents()
        more = next(b for b in shell.inspector.findChildren(QPushButton) if b.text()=="More Actions")
        more.menu().aboutToShow.emit()
        self.assertEqual(more.menu().minimumWidth(), more.width())
        self.assertEqual(buttons["Commit & Push Main"].width(), more.width())

    def test_menu_actions_keep_the_same_icon_inset_as_regular_actions(self):
        shell = self.shell()
        rows = shell.inspector.file_actions([("Open With", None), ("Copy File", lambda: None)], QMenu)
        rows["Copy File"].setIcon(rows["Open With"].icon())
        app.processEvents()

        def icon_start(button):
            image = button.grab().toImage()
            return next(x for x in range(image.width())
                        if any(image.pixelColor(x, y).lightness() > 135
                               for y in range(5, image.height() - 5)))

        self.assertAlmostEqual(icon_start(rows["Open With"]), icon_start(rows["Copy File"]), delta=1)

    def test_only_this_section_survives_an_inspector_refresh(self):
        shell = self.shell()
        inspector = shell.inspector

        def sections():
            for title in ("Contents", "Browse", "Properties"):
                inspector.section(title)
                inspector.note(title)
            app.processEvents()
            return [b for b in inspector.findChildren(QPushButton, "inspHead") if b.isVisible()]

        heads = sections()
        heads[0].setFocus(Qt.TabFocusReason)
        QTest.keyClick(heads[0], Qt.Key_Down)
        self.assertTrue(heads[1].hasFocus())
        next(a for a in heads[1].actions() if a.text() == "Only This Section").trigger()
        self.assertEqual([b.isChecked() for b in heads], [False, True, False])
        inspector.clear()
        QTest.qWait(10)
        heads = sections()
        self.assertEqual([b.isChecked() for b in heads], [False, True, False])
        next(a for a in heads[1].actions() if a.text() == "Expand All").trigger()
        self.assertTrue(all(b.isChecked() for b in heads))

    def test_dismiss_info_but_keep_warnings_visible_and_file_names_literal(self):
        banner = self.shell().banner
        banner.show_message("Preview limited", note="First 10")
        dismiss = banner.findChild(QPushButton, "dismissInfo")
        self.assertIsNotNone(dismiss)
        dismiss.click()
        self.assertTrue(banner.isHidden())
        banner.show_message("Check <b>document</b>", "warn")
        self.assertFalse(banner.isHidden())
        self.assertTrue(dismiss.isHidden())
        self.assertEqual(banner._text.textFormat(), Qt.PlainText)
        self.assertIn("Check <b>document</b>", banner.accessibleName())

    def test_toast_signals_outcome_without_colour_or_stealing_focus(self):
        shell = self.shell()
        toast = views.Toast(shell)
        shell.side_btn.setFocus()
        app.processEvents()
        toast.display("Saved", "success", shell.theme)
        self.assertEqual(toast.accessibleDescription(), "Success")
        first = toast.grab().toImage()
        toast.display("Saved", "failure", shell.theme)
        self.assertEqual(toast.accessibleDescription(), "Failure")
        self.assertTrue(shell.side_btn.hasFocus())
        self.assertNotEqual(first, toast.grab().toImage())

    def test_all_inspector_sections_have_bundled_icons(self):
        required = (
            "Video", "Audio", "Subtitle", "Data", "Container", "Chapters",
            "Attachments", "Metadata", "Message", "Event", "Contact", "Script",
            "Code", "Git Changes", "Views", "Project", "Translation", "Sheets",
            "Workbook", "Presentation",
            "Licence", "SSH Public Key", "Git Ignore", "Paragraphs", "Patterns",
            "Symbolic Link", "Vector", "Code Languages", "Dockerfile", "Makefile",
            "Run Target", "SQL", "Systemd Unit", "Desktop Entry", "Array", "Arrays",
            "Groups", "Summary", "Duplicates", "Schema", "Index Coverage", "Relationships",
        )
        for title in required:
            with self.subTest(section=title):
                name = views.SECTION_ICONS.get(title)
                self.assertIsNotNone(name)
                self.assertTrue((theme.ICONS / f"{name}.svg").is_file())

    def test_find_bar_buttons_have_icons(self):
        from qv.app.window import QuickView

        window = QuickView()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.pool.shutdown)
        bar = window._build_find_bar()
        self.addCleanup(bar.deleteLater)
        buttons = {b.accessibleName(): b for b in bar.findChildren(QPushButton)}
        for name in ("Previous Match", "Next Match", "Close Find"):
            self.assertIn(name, buttons)
            self.assertFalse(buttons[name].icon().isNull(), name)
