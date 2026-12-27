import unittest
from unittest.mock import patch

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from qv.desktop import settings_ui, theme
from qv.preview import action_ui, views
from qv.preview.dialogs import AlertDialog, PromptDialog, ShortcutSheet
from tests.desktop.test_theme import BuildsWindows, contrast


app = QApplication.instance() or QApplication([])


def scheme(background, foreground):
    palette = QPalette()
    for role in (QPalette.Window, QPalette.Base, QPalette.AlternateBase, QPalette.Button):
        palette.setColor(role, QColor(background))
    for role in (QPalette.WindowText, QPalette.ButtonText):
        palette.setColor(role, QColor(foreground))
    return palette


class Primitives(BuildsWindows, unittest.TestCase):
    def test_alert_requires_explicit_confirmation_and_preserves_literal_details(self):
        alert = AlertDialog(None, "Preview Details", "<b>Unavailable</b>")
        self.addCleanup(alert.deleteLater)
        detail = next(w for w in alert.findChildren(QLabel) if w.property("qvRole") == "messageDetail")
        self.assertEqual(detail.textFormat(), Qt.PlainText)
        alert.action_buttons["OK"].click()
        self.assertEqual(alert.chosen, "OK")
        QTimer.singleShot(0, lambda: app.activeModalWidget().reject())
        self.assertFalse(AlertDialog.question(None, "Remove", "Remove file?", destructive=True))

    def test_profile_prompt_returns_edited_text_and_cancellation(self):
        def submit():
            prompt = app.activeModalWidget()
            prompt.editor.setText("Work")
            prompt.accept()

        QTimer.singleShot(0, submit)
        self.assertEqual(PromptDialog.get_text(None, "Duplicate Profile", "Name"), ("Work", True))
        QTimer.singleShot(0, lambda: app.activeModalWidget().reject())
        self.assertEqual(PromptDialog.get_text(None, "Duplicate Profile", "Name", "Home"), ("Home", False))

    def test_shortcut_sheet_renders_bindings_and_omits_empty_sections(self):
        sheet = ShortcutSheet(None, [("Navigation", [("Go To", "Ctrl+G")]), ("Other", [])])
        self.addCleanup(sheet.deleteLater)
        self.assertEqual([w.text() for w in sheet.findChildren(QLabel, "section")], ["Navigation"])
        self.assertEqual([w.text() for w in sheet.findChildren(QLabel, "keycap")], ["Ctrl", "G"])
        sheet.findChild(QPushButton).click()
        self.assertEqual(sheet.result(), ShortcutSheet.Accepted)

    def test_settings_tooltips_and_list_indicators_share_the_panel_theme(self):
        self.assertIn("QToolTip", settings_ui.STYLE.template)
        self.assertIn(theme.TOOLTIPS, settings_ui.STYLE.template)
        indicators = theme.checkbox_style(theme.QUICKLOOK)
        self.assertIn("QListWidget::indicator:checked", indicators)
        self.assertIn("QListWidget::indicator:unchecked:hover", indicators)

    def test_semantic_colours_are_complete_and_legible(self):
        for colours in (theme.QUICKLOOK, theme.breeze(scheme("#202124", "#eeeeee")),
                        theme.breeze(scheme("#fafafa", "#191919")),
                        theme.load({"type": "light", "colors": {"editorWidget.background": "#dddddd",
                                                                "panel.border": "#bbbbbb"}}),
                        theme.load("quicklook", accent="#442255")):
            with self.subTest(background=colours["bg"], accent=colours["active"]):
                for key in ("card", "card_border", "muted", "muted_fg", "popover", "popover_border",
                            "badge_bg", "badge_fg", "badge_border", "info_bg", "info_border",
                            "warn_bg", "warn_border", "danger_bg", "danger_border", "ok_bg", "ok_border"):
                    self.assertTrue(QColor(colours[key]).isValid(), key)
                for ink, fill in (("on_active", "active"), ("on_active", "active_hover"),
                                  ("badge_fg", "badge_bg"), ("muted_fg", "muted"),
                                  ("info", "info_bg"), ("warn", "warn_bg"), ("danger", "danger_bg"),
                                  ("ok", "ok_bg")):
                    self.assertGreaterEqual(contrast(colours[ink], colours[fill]), 4.5, ink)
                self.assertNotIn("$", views.STYLE.substitute(colours))
                self.assertEqual(colours["popover"], colours["surface"])
                self.assertEqual(colours["popover_border"], colours["border"])
                info, warn = QColor(colours["info"]), QColor(colours["warn"])
                self.assertGreater(info.blue(), info.red())
                self.assertGreater(warn.red(), warn.blue())
                for suffix in ("_bg", "_border"):
                    self.assertNotEqual(colours["info" + suffix], colours["warn" + suffix])

    def test_primary_and_destructive_fills_are_visible_in_both_schemes(self):
        for colours in (theme.QUICKLOOK, theme.breeze(scheme("#fafafa", "#191919"))):
            card = views.Card()
            self.addCleanup(card.deleteLater)
            card.setStyleSheet(views.STYLE.substitute(colours))
            for variant, ink, fill in (("default", "on_active", "active"), ("destructive", "danger", "danger_bg")):
                button = views.Button("Apply", variant=variant)
                card.layout().addWidget(button)
                button.resize(140, 32)
                rendered = button.grab().toImage()
                self.assertEqual(rendered.pixelColor(12, 16).name(), colours[fill])
                self.assertEqual(button.palette().buttonText().color().name(), colours[ink])
            row = action_ui.button("Apply", colours, variant="default")
            card.layout().addWidget(row)
            row.setFixedSize(140, 32)
            image = row.grab().toImage()
            self.assertEqual(image.pixelColor(image.width() - 12, image.height() // 2).name(), colours["active"])

    def test_buttons_preserve_native_geometry_and_action_semantics(self):
        card = views.Card(padding=9, spacing=5)
        self.addCleanup(card.deleteLater)
        self.assertEqual(card.property("qvRole"), "card")
        self.assertEqual(card.layout().contentsMargins().left(), 9)
        self.assertEqual(card.layout().spacing(), 5)
        card.setStyleSheet(theme.interface_style("", {}))
        for variant in ("default", "secondary", "outline", "ghost", "destructive"):
            for size in ("xs", "sm", "md", "icon"):
                button = views.Button("Copy" if size != "icon" else "", variant=variant, size=size,
                                      icon="x", tooltip="Close", checkable=True)
                card.layout().addWidget(button)
                self.assertIsInstance(button, action_ui.FramedButton)
                self.assertEqual(button.property("variant"), variant)
                self.assertEqual(button.property("qvSize"), size)
                self.assertIsInstance(button.size(), QSize)
                self.assertFalse(button.icon().isNull())
                self.assertEqual(button.accessibleName(), "Close" if size == "icon" else "Copy")
                button.click()
                self.assertTrue(button.isChecked())
        row = action_ui.button("Open With", theme.QUICKLOOK)
        card.layout().addWidget(row)
        self.assertEqual(row.objectName(), "inspAction")
        self.assertEqual(row.property("variant"), "secondary")
        self.assertTrue(row.toolTip())
        self.assertIn('QPushButton[variant="default"]', card.styleSheet())

    def test_callouts_keep_file_text_literal_and_actions_operable(self):
        calls = []
        action = ("Retry", lambda: calls.append(True))
        for tone in ("muted", "accent", "warn", "danger", "ok"):
            badge = views.Badge("<b>File</b>", tone=tone)
            self.addCleanup(badge.deleteLater)
            self.assertEqual(badge.property("qvRole"), "badge")
            self.assertEqual(badge.property("tone"), tone)
            self.assertEqual(badge.textFormat(), Qt.PlainText)
        alert = views.Alert("Failed", tone="error", detail="<b>File</b>", action=action, dismissible=True)
        empty = views.EmptyState("Unavailable", description="<b>File</b>", action=action)
        for widget, role in ((alert, "alert"), (empty, "emptyState")):
            self.addCleanup(widget.deleteLater)
            self.assertEqual(widget.property("qvRole"), role)
            detail = next(label for label in widget.findChildren(QLabel) if label.text() == "<b>File</b>")
            self.assertEqual(detail.textFormat(), Qt.PlainText)
            next(button for button in widget.findChildren(QPushButton) if button.text() == "Retry").click()
        self.assertEqual(calls, [True, True])
        alert.show()
        next(button for button in alert.findChildren(QPushButton) if not button.text()).click()
        self.assertTrue(alert.isHidden())

    def test_live_refresh_recolours_existing_widgets_without_restarting_toast(self):
        window = self.build("breeze")
        shell = views.Shell(window.theme, "text-plain")
        window.content.addWidget(shell)
        shell.banner.show_message("Warning", "warn")
        shell.inspector.section("Properties")
        head = shell.inspector.findChild(QPushButton, "inspHead")
        old_header = head.icon().pixmap(16).toImage()
        button = views.Button("Keep", icon="file-text", colours=window.theme, checkable=True)
        button.setChecked(True)
        shell.set_body(button)
        before = button.icon().pixmap(16).toImage()
        window.toast.display("Working", "busy", window.theme)
        new = theme.breeze(scheme("#202124", "#eeeeee"))
        with patch.object(window, "_resolve_theme", side_effect=lambda: setattr(window, "theme", new)):
            window._refresh_theme()
        self.assertEqual(shell.inspector.theme, new)
        self.assertNotEqual(old_header, head.icon().pixmap(16).toImage())
        self.assertEqual(shell.banner.theme, new)
        self.assertIn(new["popover"], window.toast.styleSheet())
        self.assertTrue(window.toast.spin.isActive())
        self.assertIn(new["popover_border"], window.toast.styleSheet())
        self.assertIn("border: none", shell.tools.pill.styleSheet())
        self.assertNotEqual(before, button.icon().pixmap(16).toImage())
        self.assertTrue(button.isChecked())
        self.assertIn('qvRole="emptyState"', window.styleSheet())

    def test_recovery_message_keeps_the_action_and_literal_filename(self):
        window = self.build("quicklook")
        calls = []
        window.show_message("Missing <abc>", ("Locate", lambda: calls.append("located")))
        page = window.content.currentWidget()
        self.assertIsInstance(page, views.EmptyState)
        self.assertEqual(page.accessibleName(), "Missing <abc>")
        page.findChild(QPushButton).click()
        self.assertEqual(calls, ["located"])
