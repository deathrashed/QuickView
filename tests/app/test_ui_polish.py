"""Shared controls in preview windows and Settings."""
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible, QColor, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from tests.desktop.test_theme import _app, contrast
from qv.app import window as quickview
from qv.app.settings import Settings
from qv.desktop import theme
from qv.preview import views


class SharedControls(unittest.TestCase):
    def test_preview_switches_and_actions_stay_compact(self):
        shell = views.Shell(theme.QUICKLOOK, "folder")
        self.addCleanup(shell.deleteLater)
        shell.inspector.section("Contents")
        shell.inspector.switch("Measure Contents", ("Size", "Count"), lambda _: None)
        shell.inspector.kv("Items", "8")
        shell.inspector.kv("Size", "123 bytes")
        shell.inspector.section("Actions")
        action = shell.inspector.file_actions([("Copy File", lambda: None)])["Copy File"]
        shell.resize(800, 500)
        shell.show()
        _app.processEvents()
        button = next(b for b in shell.inspector.findChildren(QPushButton) if b.text() == "Size")
        self.assertLessEqual(button.parentWidget().height(), 28)  # 24 px targets and their margins
        self.assertLessEqual(action.height(), 25)
        self.assertGreaterEqual(action.height(), 24)
        head = shell.inspector.findChild(QPushButton, "inspHead")
        self.assertLessEqual(head.height(), 25)
        keys = shell.inspector.findChildren(views.QLabel, "inspKey")
        self.assertLessEqual(keys[1].parentWidget().y() - keys[0].parentWidget().y(), 22)
        self.assertEqual(button.grab().toImage().pixelColor(8, 8).name(), theme.QUICKLOOK["tint"])

    def test_row_hover_leaves_the_interior_clear_and_selection_stays_amber(self):
        shell = views.Shell(theme.QUICKLOOK, "folder")
        self.addCleanup(shell.deleteLater)
        shell.inspector.items([(None, "Documents", "3", lambda: None)])
        row = shell.findChild(QPushButton, "inspItem")
        row.setCheckable(True)
        shell.resize(800, 500)
        shell.show()
        _app.processEvents()
        row.clearFocus()
        QTest.mouseMove(shell.windowHandle(), shell.rect().center())
        idle = row.grab().toImage()
        QTest.mouseMove(shell.windowHandle(), row.mapTo(shell, row.rect().center()))
        hover = row.grab().toImage()
        x = hover.width() // 2
        self.assertEqual(idle.pixelColor(x, 5), hover.pixelColor(x, 5))
        self.assertGreater(hover.pixelColor(12, 0).green(), hover.pixelColor(hover.width()-12, 0).green())
        row.setChecked(True)
        selected = row.grab().toImage()
        self.assertGreater(selected.pixelColor(x, 0).red(), idle.pixelColor(x, 0).red() + 40)  # amber, but soft
        self.assertNotEqual(selected.pixelColor(x, 0).name(), theme.AMBER)
        self.assertGreater(selected.pixelColor(x, 5).red(), idle.pixelColor(x, 5).red())
        name, value = (row.layout().itemAt(i).widget() for i in range(2))
        self.assertGreaterEqual(name.x(), 6)
        self.assertGreaterEqual(row.width() - value.geometry().right() - 1, 6)
        self.assertEqual(row.height(), idle.height())

    def test_pin_is_quiet_until_selected(self):
        window = quickview.QuickView()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.pool.shutdown)
        pin = window.titlebar.pin_btn
        pin.setChecked(False)
        idle = pin.grab().toImage()
        pin.setChecked(True)
        selected = pin.grab().toImage()
        self.assertEqual(idle.pixelColor(4, 4).alpha(), 0)
        self.assertEqual(selected.pixelColor(4, 4).name(), window.theme["sel_tree"])

    def test_slider_distinguishes_completed_track_and_disabled_state(self):
        from PySide6.QtWidgets import QSlider

        slider = QSlider(Qt.Horizontal)
        self.addCleanup(slider.deleteLater)
        slider.setStyleSheet(quickview.PANEL_STYLE.substitute(theme.QUICKLOOK))
        slider.resize(200, 24)
        slider.setValue(50)
        active = slider.grab().toImage()
        slider.setEnabled(False)
        inactive = slider.grab().toImage()
        y = active.height() // 2
        self.assertEqual(active.pixelColor(20, y).name(), theme.AMBER)
        self.assertNotEqual(active.pixelColor(20, y), active.pixelColor(active.width() - 20, y))
        self.assertNotEqual(active.pixelColor(20, y), inactive.pixelColor(20, y))
        light = theme.load("breeze", QPalette(), "#ffffdd")
        slider.setEnabled(True)
        slider.setStyleSheet(quickview.PANEL_STYLE.substitute(light))
        track = slider.grab().toImage().pixelColor(20, y)
        self.assertGreaterEqual(contrast(track, light["bg"]), 3)

    def test_preview_mode_hover_highlights_the_target_without_selecting_it(self):
        shell = views.Shell(theme.QUICKLOOK, "text-plain", ("Formatted", "Source"))
        self.addCleanup(shell.deleteLater)
        shell.resize(750, 500)
        shell.show()
        _app.processEvents()
        source = next(b for b in shell.findChildren(QPushButton) if b.text() == "Source")
        QTest.mouseMove(shell.windowHandle(), shell.rect().center())
        before = source.grab().toImage()
        QTest.mouseMove(shell.windowHandle(), source.mapTo(shell, source.rect().center()))
        hovered = source.grab().toImage()
        point = hovered.rect().center()
        point.setX(hovered.width() // 8)
        self.assertNotEqual(before.pixelColor(point), hovered.pixelColor(point))
        self.assertEqual(shell.current_mode, "Formatted")

    def test_apply_gives_press_feedback_without_moving(self):
        settings = Settings()
        self.addCleanup(settings.deleteLater)
        button = settings.next
        button.setFocus()
        settings.show()
        _app.processEvents()
        before = button.grab().toImage()
        button.setDown(True)
        pressed = button.grab().toImage()
        self.assertEqual(pressed.size(), before.size())
        self.assertNotEqual(pressed, before)

    def test_search_uses_muted_text_and_a_visible_focus_ring(self):
        settings = Settings()
        self.addCleanup(settings.deleteLater)
        settings.show()
        settings.search.setFocus(Qt.TabFocusReason)
        _app.processEvents()
        placeholder = settings.search.palette().color(QPalette.PlaceholderText)
        self.assertEqual(placeholder.alpha(), 255)
        self.assertGreaterEqual(contrast(placeholder, settings.colours()["bg"]), 4.5)
        image = settings.search.grab().toImage()
        self.assertEqual(image.pixelColor(image.width() // 2, 0).name(), theme.AMBER)

    def test_checked_boxes_use_the_accent_and_a_contrasting_tick(self):
        settings = Settings()
        self.addCleanup(settings.deleteLater)
        box = settings.managers["Dolphin"]
        box.setChecked(True)
        picker = settings.fields["accent"]
        for fill, tick in ((theme.AMBER, "#000000"), ("#000080", "#ffffff")):
            with self.subTest(fill=fill):
                picker.addItem(fill, fill)
                picker.setCurrentIndex(picker.count() - 1)
                image = box.grab().toImage()
                indicator = {image.pixel(x, y) for x in range(image.height()) for y in range(image.height())}
                self.assertIn(QColor(fill).rgba(), indicator)
                self.assertIn(QColor(tick).rgba(), indicator)

    def test_preview_amber_is_subtle_on_large_surfaces(self):
        from types import SimpleNamespace

        from qv.preview import layout

        window = SimpleNamespace(theme_name="quicklook", current_kind="folder")
        values = dict(quickview.SETTINGS, accent=theme.AMBER, format_accents="off", high_contrast="off")
        panel = layout.palette(window, values)
        for role in ("sel_tree", "sel_table"):
            self.assertLess(QColor(panel[role]).lightness(), 100)
            self.assertGreaterEqual(contrast(panel[role], panel["sel_text"]), 4.5)
        self.assertGreaterEqual(contrast(panel["accent"], panel["bg"]), 4.5)
        self.assertNotEqual(panel["slider_handle"], panel["sel_tree"])
        self.assertEqual(panel["ok"], theme.QUICKLOOK["ok"])
        self.assertEqual(panel["warn"], theme.QUICKLOOK["warn"])
        self.assertEqual(theme.load("quicklook", accent=theme.AMBER)["active"], theme.AMBER)

    def test_settings_and_preview_share_the_quiet_amber_selection(self):
        settings = theme.load("quicklook", accent=theme.AMBER)
        preview = theme.load("quicklook", accent=theme.AMBER, preview=True)
        for key in ("sel_tree", "sel_table", "sel_text"):
            self.assertEqual(settings[key], preview[key])
        self.assertGreaterEqual(contrast(settings["sel_text"], settings["sel_tree"]), 4.5)

    def test_symbol_breakdown_reflects_the_visible_outline_kinds(self):
        inspector = views.Inspector(theme.QUICKLOOK)
        self.addCleanup(inspector.deleteLater)
        inspector.symbols([("C", "Example", 1, 0, None), ("f", "method", 2, 1, None),
                           ("F", "other", 4, 0, None)])
        self.assertEqual(inspector.findChild(views.StackBar).accessibleName(), "Class · 1, Function · 2")

    def test_inspector_only_tabs_to_actionable_rows(self):
        hits = []
        shell = views.Shell(theme.QUICKLOOK, "folder")
        self.addCleanup(shell.deleteLater)
        shell.inspector.symbols([("f", "Example", 42, 0, lambda line=42: hits.append(line))])
        shell.inspector.items([(None, "Attachment", "10 MB", None),
                               (None, "Largest", "20 MB", lambda: hits.append("opened"))])
        shell.resize(760, 580)
        shell.show()
        _app.processEvents()
        buttons = shell.inspector.findChildren(QPushButton)
        self.assertEqual([b.accessibleName() for b in buttons], ["Example", "Largest"])
        symbol, item = buttons
        self.assertEqual(QAccessible.queryAccessibleInterface(symbol).role(), QAccessible.Role.Button)
        self.assertTrue(symbol.focusPolicy() & Qt.TabFocus)
        symbol.setFocus()
        QTest.keyClick(symbol, Qt.Key_Space)
        QTest.keyClick(symbol, Qt.Key_Tab)
        self.assertTrue(item.hasFocus())
        QTest.mouseClick(item, Qt.LeftButton)
        self.assertEqual(hits, [42, "opened"])

    def test_custom_accent_text_is_readable_across_themes(self):
        settings = Settings()
        self.addCleanup(settings.deleteLater)
        picker = settings.fields["accent"]
        for accent in ("#ffda21", "#00ff00", "#767676", "#0000ff"):
            with self.subTest(accent=accent), patch.dict(quickview.SETTINGS, accent=accent):
                picker.addItem(accent, accent)
                picker.setCurrentIndex(picker.count() - 1)
                colours = settings.colours()
                self.assertEqual(colours["active"], accent)
                self.assertGreaterEqual(contrast(accent, colours["on_active"]), 4.5)
                window = quickview.QuickView()
                self.addCleanup(window.deleteLater)
                self.assertGreaterEqual(contrast(accent, window.theme["accent_text"]), 4.5)
                panel = theme.load({"type": "dark", "colors": {
                    "button.background": accent, "button.foreground": accent,
                }})
                self.assertGreaterEqual(contrast(accent, panel["accent_text"]), 4.5)

    def test_settings_reset_icon_only_steppers_uniform_and_popup_contained(self):
        from PySide6.QtWidgets import QComboBox, QSpinBox

        settings = Settings()
        self.addCleanup(settings.deleteLater)
        settings.resize(860, 660)
        settings.show()
        _app.processEvents()
        # Reset Section is an icon-only bubble with accessible name and neutral idle border.
        self.assertEqual(settings.reset.text(), "")
        self.assertEqual(settings.reset.accessibleName(), "Reset Section")
        self.assertEqual(settings.reset.size().toTuple(), (28, 28))
        # Uniform control height across QSpinBox, QComboBox, and QPushButton on Appearance & Media.
        for page_name in ("Appearance", "Layouts", "Media"):
            for i in range(settings.nav.count()):
                if settings.nav.item(i).text() == page_name:
                    settings.nav.setCurrentRow(i)
                    break
            _app.processEvents()
            page = settings.pages.currentWidget().widget()
            spins = [w.height() for w in page.findChildren(QSpinBox) if w.isVisible()]
            combos = [w.height() for w in page.findChildren(QComboBox) if w.isVisible()]
            self.assertTrue(spins and combos)
            self.assertLessEqual(max(spins) - min(combos), 2)
        # SearchCombo popup uses choiceFilter inside bounds with slim themed scrollbar.
        combo = settings.fields["icon_theme"]
        while combo.count() < 10:
            combo.addItem(f"Theme {combo.count()}", f"theme-{combo.count()}")
        combo.showPopup()
        _app.processEvents()
        self.assertEqual(combo.query.objectName(), "choiceFilter")
        self.assertLessEqual(combo.query.geometry().right(), combo.popup.contentsRect().right())
        self.assertIn("QScrollBar::handle:vertical", combo.popup.styleSheet())
        combo.hidePopup()
