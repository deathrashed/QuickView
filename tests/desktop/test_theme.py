# QuickView — a Quick Look style file previewer for KDE Plasma.
# Copyright (C) 2026 Mustapha Alioglou
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the
# Free Software Foundation, either version 3 of the License, or (at your
# option) any later version. This program is distributed WITHOUT ANY
# WARRANTY; see the LICENSE file, or <https://www.gnu.org/licenses/>.

"""Panel themes.

The point of most of these is the same: every stylesheet has to be fillable
by every theme. A token added to one palette and forgotten in the other
raises at the moment a user opens the thing that uses it, which is exactly
the failure a test should catch instead.
"""

import os
import sys
from pathlib import Path
import tempfile
from unittest.mock import patch
import unittest

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    import tests  # noqa: F401 - Isolate HOME, XDG paths and session buses for direct runs.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, Qt  # noqa: E402
from PySide6.QtGui import QAccessible, QColor, QPalette  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton  # noqa: E402

_app = QApplication.instance() or QApplication([sys.argv[0]])

from qv.desktop import config  # noqa: E402
from qv.app import window as quickview  # noqa: E402
from qv.desktop import theme  # noqa: E402
from qv.preview import views  # noqa: E402

THEMES = ("quicklook", "breeze")


def palette_for(name):
    return theme.load(name, QApplication.palette())


def contrast(a, b):
    def luminance(colour):
        rgb = QColor(colour).getRgbF()[:3]
        r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
                   for c in rgb]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    low, high = sorted((luminance(a), luminance(b)))
    return (high + 0.05) / (low + 0.05)


class Palettes(unittest.TestCase):
    def test_scrollbars_stand_out_on_both_surfaces(self):
        for name in THEMES:
            colours = palette_for(name)
            for surface in ("bg", "bg_alt"):
                with self.subTest(theme=name, surface=surface):
                    self.assertGreaterEqual(contrast(colours["scroll_handle"], colours[surface]), 3)

    def test_both_themes_define_exactly_the_same_tokens(self):
        # The one that actually bites: a token added to the default palette
        # and not to breeze fails only when someone opens a spreadsheet.
        keys = [set(palette_for(name)) for name in THEMES]
        self.assertEqual(keys[0], keys[1])

    def test_an_unknown_theme_falls_back_to_the_default(self):
        self.assertEqual(palette_for("nonsense"), theme.QUICKLOOK)

    def test_breeze_without_a_palette_falls_back(self):
        # load() is called before the application exists in some paths.
        self.assertEqual(theme.load("breeze", None), theme.QUICKLOOK)

    def test_every_colour_token_is_a_colour(self):
        from PySide6.QtGui import QColor

        for name in THEMES:
            for key, value in palette_for(name).items():
                if key.startswith("radius") or key == "close_side":
                    continue
                with self.subTest(theme=name, token=key):
                    self.assertTrue(QColor(value).isValid(), f"{key}={value}")

    def test_geometry_tokens_carry_their_units(self):
        for name in THEMES:
            values = palette_for(name)
            for key in ("radius_panel", "radius_btn", "radius_close"):
                self.assertTrue(values[key].endswith("px"), f"{name}.{key}")
            self.assertIn(values["close_side"], ("left", "right"))


class Stylesheets(unittest.TestCase):
    def test_every_stylesheet_fills_from_every_theme(self):
        sheets = {
            "PANEL_STYLE": quickview.PANEL_STYLE,
            "TOC_STYLE": quickview.QuickView.TOC_STYLE,
            "SHEET_STYLE": quickview.QuickView.SHEET_STYLE,
        }
        for name in THEMES:
            values = palette_for(name)
            for label, template in sheets.items():
                with self.subTest(theme=name, sheet=label):
                    css = template.substitute(values)
                    self.assertNotIn("$", css)


class DefaultLook(unittest.TestCase):
    """Quick Look is the default, with desktop colours available on request."""

    def test_dark_panel_has_distinct_surfaces_and_dividers(self):
        values = theme.QUICKLOOK
        self.assertEqual(values["bg"], "#1c1c1c")
        self.assertEqual(values["bg_alt"], "#242424")
        self.assertEqual(values["surface"], "#2c2c2c")
        self.assertEqual(values["surface_head"], "#303030")
        for key in ("btn", "border", "line", "close_bg", "tab_sel"):
            self.assertEqual(values[key], "#3b3b3b")
        self.assertEqual(values["slider_groove"], "#333333")
        for key in ("accent", "active", "slider_handle", "ring"):
            self.assertEqual(values[key], "#febb02")
        self.assertEqual(theme.load("quicklook", accent="#feb802", preview=True), values)
        for key in ("sel_tree", "sel_table"):
            self.assertEqual(values[key], "#3b3b3b")
        self.assertEqual(values["tab_sel_text"], values["text_bright"])
        self.assertEqual(values["close_hover"], "#ff5f57")  # traffic-light red
        self.assertEqual(values["radius_panel"], "12px")
        self.assertEqual(values["close_side"], "left")

    def test_the_default_setting_is_the_default_theme(self):
        self.assertEqual(
            config.load("/nonexistent/quickview.conf")["panel_theme"],
            "quicklook",
        )

    def test_a_typo_in_the_setting_does_not_leave_it_unpainted(self):
        os.environ["QUICKVIEW_PANEL_THEME"] = "breezy"
        self.addCleanup(os.environ.pop, "QUICKVIEW_PANEL_THEME", None)
        self.assertEqual(
            config.load("/nonexistent/quickview.conf")["panel_theme"],
            "quicklook",
        )

    def test_system_themes_with_flat_surfaces_keep_visible_dividers_and_labels(self):
        role = QPalette.ColorRole
        for bg, fg in (("#1c1c1c", "#eeeeee"), ("#fafafa", "#181818")):
            palette = QPalette()
            for surface in (role.Window, role.AlternateBase, role.Mid):
                palette.setColor(surface, QColor(bg))
            palette.setColor(role.WindowText, QColor(fg))
            palette.setColor(QPalette.Disabled, role.WindowText, QColor(bg))
            values = theme.load("breeze", palette)
            self.assertEqual(values["bg"], bg)
            shade = QColor(bg).lightness()
            for key, minimum in (("bg_alt", 8), ("line", 30), ("text_faint", 120)):
                self.assertGreaterEqual(abs(QColor(values[key]).lightness() - shade), minimum)

    def test_the_setting_is_documented_in_the_template_file(self):
        # Both names have to appear, or the file the user is handed on first
        # run does not mention the option at all.
        for name in THEMES:
            self.assertIn(name, config.DEFAULT_FILE)


class BuildsWindows:
    """Builds a QuickView under a named theme. A mixin rather than a base
    TestCase: subclassing a TestCase to reach a helper re-runs every test
    it declares."""

    def build(self, name, scheme_path=None, follows_desktop=False):
        if scheme_path is None:
            directory = tempfile.TemporaryDirectory()
            self.addCleanup(directory.cleanup)
            scheme_path = os.path.join(directory.name, "kdeglobals")
        # Pinned, not detected: on a Plasma machine the answer would depend
        # on which Qt plugins the test run happened to load.
        for target, value in (("kdeglobals_path", scheme_path),
                              ("qt_follows_desktop", follows_desktop)):
            mock = patch.object(theme, target, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        original = quickview.SETTINGS["panel_theme"]
        quickview.SETTINGS["panel_theme"] = name
        try:
            window = quickview.QuickView()
        finally:
            quickview.SETTINGS["panel_theme"] = original
        self.addCleanup(window.deleteLater)
        return window


class PreviewModes(unittest.TestCase):
    def test_unavailable_modes_cannot_be_selected_until_ready(self):
        shell = views.Shell(palette_for("quicklook"), "audio", ("Play", "Streams", "Lyrics"))
        self.addCleanup(shell.deleteLater)
        changes = []
        shell.mode_changed.connect(changes.append)
        shell.set_mode_visible("Lyrics", False)
        shell.set_mode_enabled("Streams", False)
        self.assertEqual(shell.available_modes, ("Play",))
        shell.activate_mode("Lyrics")
        shell.set_mode("Streams")
        self.assertEqual(shell.current_mode, "Play")
        self.assertEqual(changes, [])
        shell.set_mode_visible("Lyrics", True)
        self.assertEqual(shell.available_modes, ("Play", "Lyrics"))
        shell.activate_mode("Lyrics")
        shell.set_mode_visible("Lyrics", False)
        self.assertEqual(shell.current_mode, "Play")
        self.assertEqual(changes, ["Lyrics", "Play"])

    def test_buttons_and_programmatic_activation_share_selection_and_notify_once(self):
        shell = views.Shell(palette_for("quicklook"), "text-plain", ("Tree", "Source"))
        self.addCleanup(shell.deleteLater)
        changes = []
        shell.mode_changed.connect(lambda name: changes.append((name, shell.current_mode)))
        self.assertEqual(shell.current_mode, "Tree")
        shell.set_mode("Source")
        self.assertEqual(shell.current_mode, "Source")
        self.assertEqual(changes, [])
        tree = next(b for b in shell.findChildren(QPushButton) if b.text() == "Tree")
        tree.click()
        self.assertEqual(changes, [("Tree", "Tree")])
        shell.activate_mode("Source")
        self.assertFalse(tree.isChecked())
        self.assertEqual(changes, [("Tree", "Tree"), ("Source", "Source")])
        shell.activate_mode("Unknown")
        self.assertEqual(shell.current_mode, "Source")
        self.assertEqual(len(changes), 2)


class ThemedWindow(BuildsWindows, unittest.TestCase):
    """The widgets built with .format(**theme) rather than a Template."""

    def test_action_dialogs_use_the_preview_palette(self):
        from PySide6.QtWidgets import QDialog
        from qv.media import tools
        from qv.preview import developer, file_tools, quick_actions

        window = self.build("quicklook")
        window.current_path = "sample.png"
        window.selection = [window.current_path]
        opened = []

        def cancel(dialog):
            dialog.ensurePolished()
            self.assertIsInstance(dialog, views.ThemedDialog)
            self.assertEqual(dialog.palette().window().color(), QColor(window.theme["bg"]))
            opened.append(dialog.windowTitle())
            return QDialog.Rejected

        with patch.object(QDialog, "exec", cancel):
            tools.edit_tags(window, {})
            file_tools._report(window, "Compare", "Left", "Right")
            quick_actions.batch_images(window)
            developer.choose_language(window)
        self.assertEqual(opened, ["Edit Tags", "Compare", "Preview Changes", "Open As"])

    def test_toast_does_not_replace_the_full_title(self):
        window = self.build("quicklook")
        window.resize(750, 600)
        window.show()
        title = "Very long filename " * 8 + ".csv"
        window.set_title(title)
        window.notify("Could not open " + title, "failure")
        self.assertEqual(window.toast.accessibleName(), "Could not open " + title)
        self.assertEqual(window.titlebar.title.accessibleName(), title)

    def test_pin_sits_next_to_close_on_both_sides(self):
        for name in THEMES:
            bar = self.build(name).titlebar
            layout = bar.layout()
            self.assertEqual(abs(layout.indexOf(bar.close_btn) - layout.indexOf(bar.pin_btn)), 1)

    def test_control_icons_are_independent_of_the_file_theme(self):
        for name in THEMES:
            window = self.build(name)
            bar = window.titlebar
            shell = window._make_shell("text-plain")
            for button in (bar.close_btn, bar.pin_btn, bar.back_btn, bar.toc_btn, bar.menu_btn,
                           shell.side_btn):
                self.assertFalse(button.icon().pixmap(16).isNull(), button.accessibleName())
                self.assertTrue(button.accessibleName())

    def tab_to_sidebar(self):
        window = self.build("quicklook")
        shell = views.Shell(window.theme, "text-plain")
        window.content.addWidget(shell)
        window.resize(750, 600)
        window.set_panel_size(900, 600)
        window.show()
        QCoreApplication.processEvents()
        for _ in range(10):
            QTest.keyClick(window.focusWidget(), Qt.Key_Tab)
            if shell.side_btn.hasFocus():
                break
        self.assertTrue(shell.side_btn.hasFocus())
        return window, shell

    def test_tab_reaches_sidebar_and_keyboard_activation_preserves_preview(self):
        window, shell = self.tab_to_sidebar()
        focused = shell.side_btn.grab().toImage()
        edge = focused.pixelColor(focused.width() // 2, 0)
        self.assertGreaterEqual(contrast(edge, window.theme["btn_hover"]), 3)
        QTest.keyClick(shell.side_btn, Qt.Key_Space)
        self.assertTrue(window.isVisible())
        self.assertFalse(shell.inspector.isVisible())
        QTest.keyClick(shell.side_btn, Qt.Key_Return)
        self.assertTrue(shell.inspector.isVisible())
        QTest.keyClick(shell.side_btn, Qt.Key_Tab)
        self.assertFalse(shell.side_btn.hasFocus())
        QTest.mouseClick(shell.side_btn, Qt.LeftButton)
        self.assertTrue(shell.side_btn.hasFocus())
        self.assertFalse(shell.inspector.isVisible())
        QTest.keyClick(window, Qt.Key_Space)
        self.assertFalse(window.isVisible())

    def test_keyboard_can_switch_modes_without_changing_files(self):
        window = self.build("quicklook")
        shell = views.Shell(window.theme, "text-plain", ("Tree", "Source"))
        window.content.addWidget(shell)
        window.resize(750, 600)
        window.show()
        QCoreApplication.processEvents()
        modes = []
        shell.mode_changed.connect(modes.append)
        for mode in ("Source", "Tree"):
            button = shell._modes[mode]
            button.setFocus(Qt.TabFocusReason)
            window.setAttribute(Qt.WA_KeyboardFocusChange, True)
            QTest.keyClick(button, Qt.Key_Space)
        self.assertEqual(modes, ["Source", "Tree"])

    def test_clicking_the_already_tabbed_button_restores_preview_shortcuts(self):
        window, shell = self.tab_to_sidebar()
        QTest.mouseClick(shell.side_btn, Qt.LeftButton)
        QTest.keyClick(shell.side_btn, Qt.Key_Space)
        self.assertFalse(window.isVisible())

    def test_space_still_dismisses_a_fresh_preview(self):
        window = self.build("breeze")
        window.show()
        QCoreApplication.processEvents()
        QTest.keyClick(window, Qt.Key_Space)
        self.assertFalse(window.isVisible())

    def test_icon_controls_announce_their_actions(self):
        window = self.build("quicklook")
        title = window.titlebar
        find = window._build_find_bar()
        self.addCleanup(find.deleteLater)
        shell = views.Shell(window.theme, "text-plain")
        self.addCleanup(shell.deleteLater)
        controls = (title.close_btn, title.toc_btn, title.back_btn, title.menu_btn,
                    shell.side_btn, find.findChild(QLineEdit), *find.findChildren(QPushButton))
        names = [QAccessible.queryAccessibleInterface(c).text(QAccessible.Name) for c in controls]
        self.assertEqual(names, ["Close", "Contents", "Back", "Options", "Sidebar",
                                 "Find in Document", "Previous Match", "Next Match", "Close Find"])

    def test_long_csv_headings_and_values_fit_the_inspector(self):
        shell = views.Shell(palette_for("quicklook"), "text-csv")
        self.addCleanup(shell.deleteLater)
        heading = "Annual Revenue per Business Unit for the Current Year"
        item = "A long product name with a regional distribution code"
        shell.inspector.big(heading)
        shell.inspector.bars([(item, 150)])
        shell.resize(900, 600)
        shell.show()
        for name, value in (("inspBig", heading), ("inspCount", item)):
            label = shell.inspector.findChild(QLabel, name)
            self.assertIn("…", label.text())
            self.assertEqual(label.toolTip(), value)
            self.assertLessEqual(label.fontMetrics().horizontalAdvance(label.text()), label.width())
        bar = shell.inspector.findChild(views.Bar)
        caption = shell.inspector.findChild(QLabel, "inspCount")
        self.assertGreater(caption.width(), 84)
        self.assertIs(caption.parentWidget(), bar.parentWidget())
        self.assertLess(caption.geometry().right(), bar.geometry().left())
        self.assertAlmostEqual(caption.geometry().center().y(), bar.geometry().center().y(), delta=1)

    def test_title_keeps_both_ends_and_updates_without_a_resize(self):
        window = self.build("quicklook")
        title = window.titlebar.title
        window.resize(750, 600)
        window.show()
        name = "Report " + "quarterly " * 15 + ".csv"
        window.set_title(name)
        self.assertTrue(title.text().startswith("Report"))
        self.assertTrue(title.text().endswith(".csv"))
        self.assertIn("…", title.text())
        self.assertLessEqual(title.fontMetrics().horizontalAdvance(title.text()), title.width())
        self.assertEqual(title.accessibleName(), name)
        self.assertEqual(title.toolTip(), name)
        window.set_title("<b>Notes.txt")
        self.assertEqual(title.textFormat(), Qt.PlainText)
        self.assertEqual(title.text(), "<b>Notes.txt")
        self.assertNotIn("<b>", title.toolTip())

    def test_the_find_bar_builds_under_both_themes(self):
        for name in THEMES:
            with self.subTest(theme=name):
                self.build(name)._build_find_bar()

    def test_the_close_button_swaps_sides(self):
        left = self.build("quicklook").titlebar
        right = self.build("breeze").titlebar
        self.assertIs(left.layout().itemAt(0).widget(), left.close_btn)
        last = right.layout().count() - 1
        self.assertIs(right.layout().itemAt(last).widget(), right.close_btn)

    def test_the_title_still_takes_the_space_in_both(self):
        for name in THEMES:
            with self.subTest(theme=name):
                bar = self.build(name).titlebar
                stretch = [
                    i for i in range(bar.layout().count())
                    if bar.layout().stretch(i) == 1
                ]
                self.assertEqual(len(stretch), 1)
                self.assertIs(
                    bar.layout().itemAt(stretch[0]).widget(), bar.title
                )


class ASchemeChange(BuildsWindows, unittest.TestCase):
    """The daemon is resident: breeze has to follow a live scheme change."""

    def test_diff_rows_have_distinct_translucent_tints(self):
        dark = theme.breeze(self.dark_palette())
        light = theme.breeze(QPalette())
        for colours in (theme.QUICKLOOK, dark, light):
            tints = [QColor(colours[key]) for key in ("diff_add_bg", "diff_remove_bg", "diff_hunk_bg")]
            self.assertEqual(len({tint.name() for tint in tints}), 3)
            for tint in tints:
                self.assertTrue(0 < tint.alpha() < 80)
        self.assertNotEqual(dark["diff_add_bg"], light["diff_add_bg"])

    def test_open_tabs_and_dialog_follow_live_palette_without_losing_state(self):
        from PySide6.QtWidgets import QDialogButtonBox, QVBoxLayout

        window = self.build("breeze")
        tabs = views.SectionTabs(window.theme)
        window.content.addWidget(tabs)
        tabs.addTab(QLabel("One"), "First")
        tabs.addTab(QLabel("Two"), "Second")
        tabs.setCurrentIndex(1)
        icon = tabs.picker.icon().pixmap(16).toImage()
        dialog = views.ThemedDialog(window, "Edit")
        self.addCleanup(dialog.close)
        layout = QVBoxLayout(dialog)
        field = QLineEdit("Unsaved")
        layout.addWidget(field)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        remove = buttons.addButton("Remove", QDialogButtonBox.DestructiveRole)
        copy = buttons.addButton("Copy", QDialogButtonBox.ActionRole)
        layout.addWidget(buttons)
        dialog.show()
        self.assertEqual(buttons.button(QDialogButtonBox.Save).property("variant"), "default")
        self.assertEqual(buttons.button(QDialogButtonBox.Cancel).property("variant"), "outline")
        self.assertEqual(remove.property("variant"), "destructive")
        self.assertEqual(copy.property("variant"), "ghost")
        self.send_palette_change(window, self.dark_palette())
        self.assertEqual(tabs.currentIndex(), 1)
        self.assertIn(window.theme["ring"], tabs.tabBar().styleSheet())
        self.assertIn(window.theme["surface"], tabs.picker.styleSheet())
        self.assertNotEqual(icon, tabs.picker.icon().pixmap(16).toImage())
        self.assertEqual(dialog.palette().window().color(), QColor(window.theme["bg"]))
        self.assertEqual(field.palette().text().color(), QColor(window.theme["text"]))
        self.assertEqual(field.text(), "Unsaved")

    def test_json_and_status_colours_remain_legible_after_switching_schemes(self):
        window = self.build("breeze")
        for bg, text in (("#1c1c1c", "#eeeeee"), ("#efefef", "#171717")):
            palette = QPalette()
            palette.setColor(QPalette.Window, QColor(bg))
            palette.setColor(QPalette.AlternateBase, QColor(bg))
            palette.setColor(QPalette.WindowText, QColor(text))
            self.send_palette_change(window, palette)
            colours = window._code_colours()
            self.assertGreater(len(set(colours.values())), 2)
            for key, colour in dict(colours, ok=window.theme["ok"], warn=window.theme["warn"]).items():
                with self.subTest(bg=bg, key=key):
                    for surface in ("bg", "bg_alt"):
                        self.assertGreaterEqual(contrast(colour, window.theme[surface]), 4.5)

    def send_palette_change(self, window, palette):
        app = QApplication.instance()
        original = app.palette()
        app.setPalette(palette)
        self.addCleanup(app.setPalette, original)
        # Delivered by Qt, not handed to the window directly: the whole
        # question is whether the handler is on the method Qt actually
        # calls, and posting the event by hand answers it the wrong way.
        QCoreApplication.processEvents()

    def dark_palette(self):
        palette = QPalette()
        palette.setColor(QPalette.ColorRole.Window, QColor("#1b1e20"))
        palette.setColor(QPalette.ColorRole.WindowText, QColor("#fcfcfc"))
        return palette

    def test_breeze_repaints_from_the_new_scheme(self):
        window = self.build("breeze")
        before = window.theme["bg"]
        self.send_palette_change(window, self.dark_palette())
        self.assertNotEqual(window.theme["bg"], before)
        self.assertEqual(window.theme["bg"], "#1b1e20")

    def test_quicklook_ignores_it(self):
        # The whole point of the fixed theme is that it looks the same
        # whatever the desktop is set to.
        window = self.build("quicklook")
        before = dict(window.theme)
        self.send_palette_change(window, self.dark_palette())
        self.assertEqual(window.theme, before)


class IconThemes(BuildsWindows, unittest.TestCase):
    def test_files_render_even_without_a_matching_icon_theme(self):
        from PySide6.QtGui import QIcon
        original = QIcon.themeName()
        self.addCleanup(QIcon.setThemeName, original)
        QIcon.setThemeName("quickview-test-missing")
        window = self.build("breeze")
        for name, folder in (("docs", True), ("unusual.qvunknown", False)):
            self.assertFalse(window._file_icon(name, folder).pixmap(24).isNull())


class SavedDesktopScheme(BuildsWindows, unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = os.path.join(self.directory.name, "kdeglobals")

    def write_scheme(self, dark, atomic=False):
        path = self.path + ".new" if atomic else self.path
        bg, text = ("32,35,38", "252,252,252") if dark else ("239,240,241", "35,38,41")
        with open(path, "w") as out:
            out.write(f"[Colors:Window]\nBackgroundNormal={bg}\nForegroundNormal={text}\n"
                      f"ForegroundInactive=127,128,129\n"
                      f"[Colors:View]\nBackgroundNormal={bg}\nForegroundNormal={text}\n"
                      f"[Colors:Button]\nBackgroundNormal={bg}\nForegroundNormal={text}\n")
        if atomic:
            os.replace(path, self.path)

    def wait_for_background(self, window, expected):
        from PySide6.QtTest import QTest
        for _ in range(100):
            QTest.qWait(20)
            if window.theme["bg"] == expected:
                return
        self.assertEqual(window.theme["bg"], expected)

    def test_starts_with_saved_dark_colours_even_with_a_light_qt_palette(self):
        self.write_scheme(True)
        window = self.build("breeze", self.path)
        self.assertEqual(window.theme["bg"], "#202326")
        self.assertEqual(window.theme["text"], "#fcfcfc")

    def test_watches_repeated_atomic_replacements_while_hidden(self):
        self.write_scheme(True)
        window = self.build("breeze", self.path)
        for dark, expected in ((False, "#eff0f1"), (True, "#202326"), (False, "#eff0f1")):
            self.write_scheme(dark, atomic=True)
            self.wait_for_background(window, expected)
        self.assertFalse(window.isVisible())

    def test_other_files_in_the_folder_do_not_reread_the_scheme(self):
        from PySide6.QtTest import QTest
        self.write_scheme(True)
        window = self.build("breeze", self.path)
        # Counted on this window alone: windows left by earlier tests watch
        # temp folders that are being deleted, and those refresh too.
        with patch.object(window, "_refresh_theme",
                          wraps=window._refresh_theme) as read:
            # Another app saving its settings the way KDE does.
            other = os.path.join(self.directory.name, "otherrc")
            with open(other + ".new", "w") as out:
                out.write("[General]\nx=1\n")
            os.replace(other + ".new", other)
            QTest.qWait(400)
            self.assertEqual(read.call_count, 0)
            self.write_scheme(False, atomic=True)
            self.wait_for_background(window, "#eff0f1")

    def test_recolours_open_content_without_rebuilding_it(self):
        self.write_scheme(True)
        window = self.build("breeze", self.path)
        bar = window._build_find_bar()
        window.content.addWidget(bar)
        window._find_input.setText("keep this query")
        window._show_sheets_widget(
            [{"rows": [["Name", "Count"], ["Example", "12"]], "cols": 2}], False
        )
        table = window.findChild(quickview.QTableWidget)
        table.setCurrentCell(1, 1)
        self.write_scheme(False, atomic=True)
        self.wait_for_background(window, "#eff0f1")
        self.assertEqual(window._find_input.text(), "keep this query")
        self.assertIn("#232629", window._find_input.styleSheet())
        self.assertEqual(table.currentRow(), 1)
        self.assertEqual(table.currentColumn(), 1)
        self.assertEqual(table.item(0, 0).foreground().color().name(), "#232629")

    def test_missing_or_malformed_file_keeps_qt_colours(self):
        palette = QApplication.palette()
        self.assertEqual(theme.desktop_palette(palette, self.path), palette)
        with open(self.path, "w") as out:
            out.write("not an ini file")
        self.assertEqual(theme.desktop_palette(palette, self.path), palette)

    def test_bad_colour_keeps_the_corresponding_qt_role(self):
        with open(self.path, "w") as out:
            out.write("[Colors:Window]\nBackgroundNormal=999,0,0\nForegroundNormal=1,2,3\n")
        palette = QApplication.palette()
        result = theme.desktop_palette(palette, self.path)
        self.assertEqual(result.color(QPalette.Window), palette.color(QPalette.Window))
        self.assertEqual(result.color(QPalette.WindowText).name(), "#010203")

    def test_fixed_quicklook_still_ignores_saved_colours(self):
        self.write_scheme(False)
        window = self.build("quicklook", self.path)
        self.assertEqual(window.theme, theme.QUICKLOOK)

    def test_a_desktop_plugin_wins_over_saved_colours(self):
        # Under Plasma with Kvantum, Qt's palette is the one every other app
        # shows; kdeglobals must not be laid over it, nor watched.
        self.write_scheme(True)
        window = self.build("breeze", self.path, follows_desktop=True)
        expected = theme.load("breeze", QApplication.palette())
        self.assertEqual(window.theme["bg"], expected["bg"])
        self.assertEqual(window.theme["text"], expected["text"])
        self.assertIsNone(window._scheme_watcher)

    def test_faint_text_stays_dimmer_than_text(self):
        for inactive in (True, False):
            with self.subTest(foreground_inactive=inactive):
                with open(self.path, "w") as out:
                    out.write("[Colors:Window]\nBackgroundNormal=32,35,38\n"
                              "ForegroundNormal=252,252,252\n")
                    if inactive:
                        out.write("ForegroundInactive=127,128,129\n")
                values = theme.load("breeze", theme.desktop_palette(
                    QApplication.palette(), self.path))
                self.assertEqual(values["text"], "#fcfcfc")
                self.assertNotEqual(values["text_faint"], values["text"])


class FindingTheDesktop(unittest.TestCase):
    def maps(self, *names):
        return "".join(
            f"7f00-7f10 r-xp 0 00:00 1 /usr/lib/qt6/plugins/platformthemes/{n}\n"
            for n in names
        ) + "7f20-7f30 r-xp 0 00:00 2 /usr/lib/libQt6Core.so.6\n"

    def test_a_palette_plugin_counts(self):
        for plugin in ("KDEPlasmaPlatformTheme6.so", "libqt6ct.so", "libqgtk3.so"):
            with self.subTest(plugin=plugin):
                self.assertTrue(theme.qt_follows_desktop(self.maps(plugin)))

    def test_no_plugin_or_only_the_portal_does_not(self):
        self.assertFalse(theme.qt_follows_desktop(self.maps()))
        self.assertFalse(theme.qt_follows_desktop(
            self.maps("libqxdgdesktopportal.so")))

    def test_an_empty_xdg_config_home_means_the_default(self):
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": ""}):
            self.assertEqual(theme.kdeglobals_path(),
                             os.path.expanduser("~/.config/kdeglobals"))


if __name__ == "__main__":
    unittest.main()
