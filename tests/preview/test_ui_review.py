"""Fixes from the full UI review: keyboard, light theme, damaged files, control sizes."""

import json
import unittest
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton, QCheckBox, QLabel, QPushButton, QSlider, QTableWidget,
)

from qv.app import window as q
from qv.app.settings import Settings
from qv.desktop import theme
from qv.preview import developer, views
from tests.desktop.test_theme import contrast
from tests.preview import test_data_views
from tests.support.qt import app


def light_palette():
    palette, role = QPalette(), QPalette.ColorRole
    for key, colour in ((role.Window, "#eff0f1"), (role.WindowText, "#232629"), (role.Base, "#ffffff"),
                        (role.AlternateBase, "#e3e5e7"), (role.Button, "#fcfcfc"), (role.ButtonText, "#232629"),
                        (role.Highlight, "#3daee9"), (role.HighlightedText, "#ffffff")):
        palette.setColor(key, QColor(colour))
    return palette


LIGHT = theme.load("breeze", light_palette())


class Review(unittest.TestCase):
    setUp, preview = test_data_views.DataViews.setUp, test_data_views.DataViews.preview

    def labels(self, widget):
        return [label.text() for label in widget.findChildren(QLabel)]

    def buttons(self, widget):
        return {b.accessibleName() or b.text() for b in widget.findChildren(QPushButton) if not b.isHidden()}

    def open(self, name, data=b""):
        path = self.root / name
        path.write_bytes(data)
        self.w.show_files([str(path)])
        app.processEvents()
        return path

    def sheet(self):
        return self.w._sheet_table({"rows": [["a", "b"], ["1", "2"]], "cols": 2})


class Keyboard(Review):
    def test_tab_leaves_a_table(self):
        shell = self.preview("n.csv", "name,units\na,1\nb,5\n")
        table = shell.body().findChild(QTableWidget) or shell.body()
        table.setFocus()
        QTest.keyClick(table, Qt.Key_Tab)
        self.assertIsNot(self.w.focusWidget(), table)
        sheet = self.sheet()[0]
        self.addCleanup(sheet.deleteLater)
        self.assertFalse(sheet.tabKeyNavigation())

    def test_tab_leaves_the_other_tables_too(self):
        from qv.images import tools
        from qv.preview import comparison, extra_widgets

        shell = self.w._make_shell(q.QIcon(), ())
        doc = {"kind": "DBF", "headers": ["a", "b"], "rows": [["1", "2"]]}
        page = extra_widgets.body(self.w, shell, doc, {}, None)
        self.addCleanup(page.deleteLater)
        made = [tools._exif_table(), comparison._table(["a"], [["1"]]),
                page if isinstance(page, QTableWidget) else page.findChild(QTableWidget)]
        for table in made:
            self.addCleanup(table.deleteLater)
            self.assertFalse(table.tabKeyNavigation())

    def tab_stops(self):
        first, stops = None, []
        self.w.titlebar.open_btn.setFocus(Qt.TabFocusReason)
        while (widget := self.w.focusWidget()) is not first and len(stops) < 120:
            first = first or widget
            stops.append(widget)
            QTest.keyClick(widget, Qt.Key_Tab)
        return stops

    def test_tab_follows_the_screen_from_the_title_down(self):
        shell = self.preview("n.csv", "name,units\na,1\nb,5\n")
        regions = (self.w.titlebar, shell.bar, shell.body(), shell._side, shell.path_bar)
        stops = self.tab_stops()
        seen = [next((i for i, r in enumerate(regions) if r is w or r.isAncestorOf(w)), None) for w in stops]
        seen = [i for i in seen if i is not None]
        self.assertEqual(set(seen), set(range(5)))
        self.assertEqual(sum(b < a for a, b in zip(seen, seen[1:])), 1, seen)  # back round to the title bar
        header = [w.mapTo(shell, w.rect().topLeft()).x() for w in stops if shell.bar.isAncestorOf(w)]
        self.assertEqual(header, sorted(header))

    def test_shift_tab_walks_the_same_way_back(self):
        self.preview("n.csv", "name,units\na,1\nb,5\n")
        stops = self.tab_stops()
        stops[3].setFocus()
        QTest.keyClick(stops[3], Qt.Key_Backtab)
        self.assertIs(self.w.focusWidget(), stops[2])

    def test_every_control_shows_where_the_keyboard_is(self):
        for panel in (theme.load("quicklook"), LIGHT):
            shell = views.Shell(panel, "text-plain", ("Table", "Source"))
            self.addCleanup(shell.deleteLater)
            shell.path_bar = shell.zoom
            shell.tools.action("Copy Contents", lambda: None)
            for i, (name, parent) in enumerate((("barBtn", shell.bar), ("inspAction", shell.inspector), ("inspCopy", shell.inspector),
                                 ("typeChip", shell.inspector), ("splitSource", shell.inspector))):
                button = QPushButton("Some", parent, objectName=name)
                button.setGeometry(4, 60 + 30 * i, 60, 26)
            reset = QPushButton("Reset", shell.zoom)
            shell.zoom.layout().addWidget(reset)
            box = QCheckBox(shell.inspector)
            box.setGeometry(70, 60, 26, 26)
            shell.zoom.show()
            shell.resize(900, 600)
            shell.show()
            shell.activateWindow()
            app.processEvents()
            for control in (*shell.findChildren(QPushButton), *shell.findChildren(QCheckBox)):
                if not control.isVisible() or not control.focusPolicy() & Qt.TabFocus or control.visibleRegion().isEmpty():
                    continue
                with self.subTest(theme=panel["bg"], control=control.objectName() or control.text() or control.accessibleName() or repr(control)):
                    shell.setFocusPolicy(Qt.StrongFocus)
                    shell.setFocus()
                    area = QRect(control.mapTo(shell, QPoint()), control.size())
                    before = shell.grab(area).toImage()
                    control.setFocus(Qt.TabFocusReason)
                    after = shell.grab(area).toImage()
                    best = max(contrast(before.pixelColor(x, y), after.pixelColor(x, y))
                               for x in range(after.width()) for y in range(after.height()))
                    self.assertGreaterEqual(best, 3)

    def test_a_focused_slider_shows_it(self):
        for panel in (theme.load("quicklook"), LIGHT):
            slider = QSlider(Qt.Horizontal)
            self.addCleanup(slider.deleteLater)
            slider.setStyleSheet(q.PANEL_STYLE.substitute(panel))
            slider.resize(200, 24)
            slider.setValue(50)
            slider.show()
            slider.activateWindow()
            app.processEvents()
            slider.clearFocus()
            before = slider.grab().toImage()
            slider.setFocus(Qt.TabFocusReason)
            after = slider.grab().toImage()
            best = max(contrast(before.pixelColor(x, y), after.pixelColor(x, y))
                       for x in range(70, 130) for y in range(24))
            self.assertGreaterEqual(best, 3, panel["bg"])


class LightTheme(Review):
    def test_default_code_colours_follow_the_panel(self):
        from pygments.styles import get_style_by_name
        from pygments.token import Comment, Keyword, Name, Number, String

        settings = dict(q.SETTINGS, code_style="one-dark", code_light="auto", code_dark="auto")
        self.assertEqual(developer.syntax_style(settings, True), "one-dark")
        style = get_style_by_name(developer.syntax_style(settings, False))
        for token in (Comment, Keyword, Name.Class, Name.Builtin, Number, String):
            colour = style.style_for_token(token)["color"]
            if colour:
                self.assertGreaterEqual(contrast("#" + colour, LIGHT["bg"]), 4.5, token)

    def test_a_chosen_code_style_is_kept(self):
        settings = dict(q.SETTINGS, code_style="dracula", code_light="auto")
        self.assertEqual(developer.syntax_style(settings, False), "dracula")

    def test_every_file_kind_has_a_colour_that_shows(self):
        for panel in (theme.load("quicklook"), LIGHT):
            drawn = [views.mark(colour, panel) for _, colour in views.CATEGORIES]
            self.assertEqual(len(set(drawn)), len(drawn))
            for name, colour in zip(views.CATEGORY_COLOUR, drawn):
                if QColor(colour).hsvSaturation() == 0:
                    self.assertGreaterEqual(contrast(colour, panel["bg_alt"]), 2, name)
        self.assertEqual([views.mark(c, theme.load("quicklook")) for _, c in views.CATEGORIES],
                         [c for _, c in views.CATEGORIES])

    def test_follow_system_uses_one_accent(self):
        self.assertEqual(LIGHT["active"], "#3daee9")
        self.assertEqual(LIGHT["active"], LIGHT["sel_tree"])

    def test_small_captions_are_readable(self):
        for key in ("text_muted", "text_faint", "text_status"):
            for surface in ("bg", "bg_alt"):
                self.assertGreaterEqual(contrast(LIGHT[key], LIGHT[surface]), 5.5)
        shell = views.Shell(LIGHT, "text-plain")
        self.addCleanup(shell.deleteLater)
        shell.bar.set_stats([("Size", "1 kB")])
        caption = shell.bar.findChild(QLabel, "statCap")
        caption.ensurePolished()
        self.assertGreaterEqual(caption.fontInfo().pixelSize(), 11)


class Files(Review):
    def test_a_damaged_file_says_so_and_hides_what_cannot_work(self):
        for name, data, noun in (("a.png", b"\x89PNG\r\n\x1a\nnope", "image"), ("a.pdf", b"%PDF-1.4 nope", "PDF")):
            with self.subTest(name=name), patch("shutil.which", lambda tool: "/usr/bin/" + tool):
                path = self.open(name, data)
                self.w._clear_widgets()
                self.w.show_fallback(str(path), self.w.mime_db.mimeTypeForFile(str(path)).name())
                shell = self.w._shell
                self.assertFalse(shell.banner.isHidden())
                said = " ".join(self.labels(shell.banner))
                self.assertIn(f"This {noun} could not be read", said)
                self.assertIn("damaged", said)
                self.assertEqual(shell.current_mode, "Overview")
                offered = self.buttons(shell)
                for label in ("Set Wallpaper", "Copy Image", "Flatten Image", "Merge PDFs", "Split PDF", "Rotate Page",
                              "Export Page", "Copy Text", "Extract Images", "Print"):
                    self.assertNotIn(label, offered)
                self.assertNotIn("BINARY FILE", self.labels(shell))
                self.assertIn("Copy File", offered)

    def test_an_unknown_file_is_not_called_damaged(self):
        self.open("a.zzz", b"\x01\x02\x00\x03" * 20)
        self.assertTrue(self.w._shell.banner.isHidden())

    def test_an_empty_folder_says_so_where_the_files_would_be(self):
        folder = self.root / "empty"
        folder.mkdir()
        for mode in ("Grid", "List", "Tree"):
            self.w._folder_mode = mode
            with patch.object(q, "QThreadPool"):
                self.w.show_files([str(folder)])
            app.processEvents()
            shell = self.w._shell
            note = shell.findChild(QLabel, "emptyFolder")
            self.assertIsNotNone(note, mode)
            self.assertTrue(note.isVisible(), mode)
            self.assertIn("This folder is empty", note.text())
        (folder / ".hidden").write_text("x")
        with patch.object(q, "QThreadPool"):
            self.w.show_files([str(folder)])
        app.processEvents()
        self.assertIn("1 hidden item", self.w._shell.findChild(QLabel, "emptyFolder").text())

    def test_a_missing_file_offers_its_folder_instead_of_open(self):
        gone = self.root / "gone.txt"
        self.w.show_files([str(gone)])
        app.processEvents()
        self.assertTrue(self.w.titlebar.open_btn.isHidden())
        button = next(b for b in self.w.content.parentWidget().findChildren(QPushButton) if b.text() == "Show Folder")
        with patch.object(q, "QThreadPool"):
            button.click()
        self.assertEqual(self.w.current_path, str(self.root))
        self.assertFalse(self.w.titlebar.open_btn.isHidden())

    def test_html_has_the_same_frame_as_other_documents(self):
        class Page(QLabel):
            pass

        with patch.object(q.QuickView, "_web_view", lambda window, path: Page("page")), patch.object(
                self.w, "screen_avail", return_value=QRect(0, 0, 1440, 960)):
            path = self.open("page.html", b"<h1>Hello</h1>")
        shell = self.w._shell
        self.assertIsNotNone(shell)
        self.assertEqual(shell.available_modes, ("Rendered", "Source"))
        self.assertEqual(shell.current_mode, "Rendered")
        self.assertIsInstance(shell.body(), Page)
        self.assertTrue(self.w.titlebar.mode_btn.isHidden())
        self.assertGreaterEqual(self.w._panel_size.width(), 1080)  # room for a page beside the sidebar
        self.assertIn("Copy File", self.buttons(shell.inspector))
        shell.activate_mode("Source")
        app.processEvents()
        self.assertTrue(self.w._showing_source)
        self.assertEqual(self.w.current_path, str(path))


class Controls(Review):
    def test_controls_are_at_least_24_pixels(self):
        shell = self.preview("n.csv", "name,units\na,1\nb,5\nc,9\n")
        self.w.show()
        app.processEvents()
        small = [(b.accessibleName() or b.text(), b.width(), b.height()) for b in shell.findChildren(QAbstractButton)
                 if b.isVisible() and b.accessibleName() + b.text() and min(b.width(), b.height()) < 24]
        self.assertEqual(small, [])

    def test_palette_swatches_are_wide_enough_to_hit(self):
        from qv.images import tools

        shell = views.Shell(theme.QUICKLOOK, "image")
        self.addCleanup(shell.deleteLater)
        colours = ("#FFFFFF", "#111111", "#222222", "#333333", "#444444", "#555555")
        panel = shell.image_tools = MagicMock(colours=colours, shares=list(zip(colours, (.9, .02, .02, .02, .02, .02))),
                                              selected_colour=colours[0], colour_format=0)
        panel.colour_text = str
        tools.palette(shell.inspector, shell)
        shell.resize(900, 600)
        shell.show()
        app.processEvents()
        swatches = [b for b in shell.inspector.findChildren(QPushButton) if b.accessibleName().startswith("Copy #")]
        self.assertGreater(len(swatches), 5)
        self.assertGreaterEqual(min(min(b.width(), b.height()) for b in swatches), 24)

    def test_apply_waits_for_a_change(self):
        settings = Settings()
        self.addCleanup(settings.deleteLater)
        self.assertEqual(settings.pending.text(), "No Changes")
        self.assertFalse(settings.next.isEnabled())
        settings.fields["reduced_motion"].toggle()
        self.assertTrue(settings.next.isEnabled())
        settings.fields["reduced_motion"].toggle()
        self.assertFalse(settings.next.isEnabled())

    def test_settings_search_icon_is_named_and_sizes_use_one_unit(self):
        settings = Settings()
        self.addCleanup(settings.deleteLater)
        self.assertTrue(settings.search_icon.text())
        sample = " ".join(self.labels(settings))
        self.assertIn("1.8 MB", sample)
        self.assertNotIn("1.8 MiB", sample)

    def test_an_empty_file_uses_the_same_size_words(self):
        shell = self.preview_text("")
        self.assertIn("0 bytes", self.labels(shell.banner))

    def preview_text(self, text):
        path = self.root / "a.txt"
        path.write_text(text)
        self.w.show_files([str(path)])
        self.w._render_job.frame(json.dumps({"text": text}).encode())
        app.processEvents()
        return self.w._shell

    def test_recent_dates_are_not_an_alarm(self):
        import time

        now = time.time()
        tints = [self.w._age_tint(now - days * 86400) for days in (0, 3, 14)]
        self.assertEqual(tints[0], theme.AMBER)
        self.assertNotIn(theme.SCARLET, tints)
        self.assertEqual(len(set(tints)), 3)


class Audio(Review):
    def test_a_quiet_recording_still_fills_the_waveform(self):
        from qv.media import tools

        image = QImage(100, 60, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        for x in range(100):
            for y in range(27, 33):
                image.setPixelColor(x, y, QColor("white"))
        from PySide6.QtGui import QPixmap

        wave = tools.fill_height(QPixmap.fromImage(image)).toImage()
        self.assertEqual(wave.height(), 60)
        for y in (2, 30, 57):
            self.assertGreater(wave.pixelColor(50, y).alpha(), 128)

    def test_silence_is_left_alone(self):
        from PySide6.QtGui import QPixmap
        from qv.media import tools

        blank = QPixmap(100, 60)
        blank.fill(Qt.transparent)
        self.assertEqual(tools.fill_height(blank).size(), blank.size())

    def test_audio_without_artwork_shows_a_music_symbol(self):
        with patch.object(q.QuickView, "_file_icon", return_value=q.QIcon()):
            self.open("a.ogg", b"OggS")
            art = self.w._shell.findChild(q.QWidget, "albumArt")
        self.assertFalse(art.pixmap().isNull())
        title = next(label for label in self.w._shell.findChildren(QLabel) if label.text() == "a.ogg" and label.y() > art.y())
        self.assertLess(title.y() - art.geometry().center().y(), 90)  # under the symbol, not at the foot of the page
        art.setPixmap(art.pixmap())  # real artwork takes the space again
        app.processEvents()
        self.assertGreater(art.height(), 160)

    def test_a_table_corner_is_named(self):
        shell = self.preview("n.csv", "name,units\na,1\nb,5\n")
        corners = [b for b in shell.findChildren(QAbstractButton) if b.objectName() == "qt_tableview_cornerbutton"]
        self.assertTrue(all(b.accessibleName() for b in corners))


if __name__ == "__main__":
    unittest.main()
