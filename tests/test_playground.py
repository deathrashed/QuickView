"""Exercise the sample-only playground through its public controls."""

import unittest

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QSlider,
    QSpinBox,
    QTableWidget,
)

from scripts.playground import Lab


class Components(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.lab = Lab()
        self.addCleanup(self.lab.deleteLater)
        self.lab.show()
        self.lab.library.setCurrentText("Component Library")
        self.assertEqual(self.lab.library.currentText(), "Component Library")

    def select(self, query):
        self.lab.find.setText(query)
        self.app.processEvents()
        return self.lab.dynamic

    def press(self, text):
        next(
            b for b in self.lab.dynamic.findChildren(QPushButton) if b.text() == text
        ).click()

    def test_examples_extend_each_library_with_different_sized_workflows(self):
        from scripts.playground import LIBRARIES

        counts = set()
        for name, (_, _, _, titles) in LIBRARIES.items():
            page = self.select(name)
            self.assertGreater(len(titles), 4, name)
            counts.add(len(titles))
            self.assertEqual(
                [card.accessibleName() for card in page.cards], list(titles)
            )
        self.assertGreaterEqual(len(counts), 3)

    def test_column_controls_and_audio_queue_change_the_preview(self):
        page = self.select("Column Chooser")
        table = page.findChild(QTableWidget)
        from PySide6.QtWidgets import QCheckBox

        next(b for b in page.findChildren(QCheckBox) if b.text() == "Type").click()
        self.assertTrue(table.isColumnHidden(1))
        self.press("Compact")
        self.assertLess(table.verticalHeader().defaultSectionSize(), 40)
        page = self.select("Review Queue")
        self.press("Remove")
        self.assertEqual(page.findChild(QListWidget).count(), 1)
        self.press("Undo")
        self.assertEqual(page.findChild(QListWidget).count(), 2)

    def test_image_adjustments_and_new_chart_types_share_selection(self):
        page = self.select("Stamp Angle")
        canvas = page.findChild(QLabel, "watermarkPreview")
        old = canvas.pixmap().toImage()
        next(
            s for s in page.findChildren(QSlider) if s.accessibleName() == "Stamp Angle"
        ).setValue(30)
        self.assertNotEqual(old, canvas.pixmap().toImage())
        self.press("Original")
        self.assertNotEqual(old, canvas.pixmap().toImage())
        page = self.select("Pie Chart")
        from PySide6.QtWidgets import QComboBox

        page.findChild(QComboBox, "chartFile").setCurrentIndex(3)
        for s in page.findChildren(QSlider):
            self.assertIn("Orbit.png", s.accessibleDescription())

    def test_pie_and_treemap_pick_files_by_segment(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        for name in ("Pie Chart", "Treemap"):
            page = self.select(name)
            plot = next(
                s for s in page.findChildren(QSlider) if s.accessibleName() == name
            )
            plot.grab()
            plot.setValue(4)
            pt = (
                QPoint(plot.width() // 2 + 10, plot.height() // 2 - 40)
                if name == "Pie Chart"
                else QPoint(18, 18)
            )
            QTest.mouseClick(plot, Qt.LeftButton, pos=pt)
            self.assertIn("Obsidian.flac", plot.accessibleDescription())

    def test_artwork_effects_render_different_frames(self):
        from scripts.playground_graphics import Effect

        for name in ("Pixel Reveal", "Ripple", "Spotlight", "Marquee", "Blur Text"):
            page = self.select(name)
            widget = next(
                w for w in page.findChildren(Effect) if w.accessibleName() == name
            )
            widget.frame(0.15)
            first = widget.grab().toImage()
            widget.frame(1)
            self.assertNotEqual(first, widget.grab().toImage(), name)

    def test_sidebar_opens_a_related_screen_and_returns_to_library(self):
        self.select("MudBlazor")
        jump = self.lab.findChild(QPushButton, "relatedScreen")
        self.assertIn("Media Preview", jump.text())
        jump.click()
        self.assertEqual(self.lab.scene, "Media Preview")
        self.assertEqual(self.lab.surface.study, "Cue Points")
        jump.click()
        self.assertEqual(self.lab.scene, "MudBlazor")

    def test_search_by_component_then_filter_and_sort_files(self):
        page = self.select("Multi Select")
        self.assertEqual(self.lab.title.text(), "Blueprint")
        table = page.findChild(QTableWidget)
        self.assertEqual(table.rowCount(), 8)
        self.assertEqual(table.horizontalHeaderItem(2).text(), "MB")
        table.sortItems(2, Qt.AscendingOrder)
        self.assertEqual(table.item(0, 0).text(), "Route.json")
        self.press("Audio")
        self.assertEqual(table.rowCount(), 2)
        self.press("Images")
        self.assertEqual(table.rowCount(), 4)
        page.findChild(QSpinBox).setValue(800)
        self.assertEqual(table.rowCount(), 2)
        self.lab.replay()
        self.assertEqual(self.lab.dynamic.findChild(QTableWidget).rowCount(), 8)
        self.lab.library.setCurrentText("QuickView Screens")
        self.assertEqual(self.lab.title.text(), "Folder Preview")

    def test_search_clear_and_transfer(self):
        page = self.select("Vercel")
        field = page.findChild(QLineEdit)
        results = page.findChild(QListWidget)
        field.setText("SESSION")
        self.assertEqual(results.count(), 1)
        self.assertEqual(results.item(0).text(), "Session.wav")
        self.press("Clear")
        self.assertEqual(results.count(), 8)
        page = self.select("Transfer")
        self.assertEqual(self.lab.title.text(), "Layui")
        left, right = page.findChildren(QListWidget)
        self.press("Add")
        self.assertEqual((left.count(), right.count()), (7, 1))
        self.press("Remove")
        self.assertEqual((left.count(), right.count()), (8, 0))

    def test_charts_have_keyboard_readouts_and_fixed_motion_endpoints(self):
        from PySide6.QtTest import QTest

        self.lab.fields["Motion"].setCurrentText("Off")
        for name in ("Radar Chart", "Bar List", "Heatmap"):
            page = self.select(name)
            chart = next(
                (w for w in page.findChildren(QSlider) if w.accessibleName() == name),
                None,
            )
            self.assertIsNotNone(chart, name)
            QTest.keyClick(chart, Qt.Key_Right)
            self.assertEqual(chart.value(), 1)
            expected = "Twilight.svg" if name == "Bar List" else "Session.wav"
            self.assertIn(expected, chart.accessibleDescription())
        for name, text in (("Number Ticker", "4,096 MB"), ("Split Text", "Fieldwork")):
            page = self.select(name)
            self.assertTrue(
                any(w.text() == text for w in page.findChildren(QLabel)), name
            )

    def test_file_selection_links_sorted_and_unsorted_charts(self):
        from PySide6.QtWidgets import QComboBox

        page = self.select("Tremor")
        charts = {w.accessibleName(): w for w in page.findChildren(QSlider)}
        charts["Bar List"].setValue(1)
        self.assertIn("Twilight.svg", charts["Spark Area"].accessibleDescription())
        picker = page.findChild(QComboBox, "chartFile")
        picker.setCurrentText("Session.wav")
        for chart in charts.values():
            self.assertIn("Session.wav", chart.accessibleDescription())
        page = self.select("BoardUI")
        charts = {w.accessibleName(): w for w in page.findChildren(QSlider)}
        charts["Heatmap"].setValue(6)
        self.assertIn("Readings.csv", charts["Stage Bars"].accessibleDescription())
        self.assertIn("8 files", charts["Funnel"].accessibleDescription())

    def test_library_coverage_and_review_flow(self):
        expected = {
            "Vercel UI",
            "MudBlazor",
            "Radix Themes",
            "Radix Primitives",
            "Layui",
            "Fluent UI",
            "Blueprint",
            "Magic UI",
            "Vant",
            "Headless UI",
            "HeroUI",
            "React Bits",
            "Recharts",
            "shadcn/ui",
            "Tremor",
            "daisyUI",
            "Mantine",
            "BoardUI",
            "Ant Design",
            "PyHuskarUI",
        }
        nav = self.lab.nav
        self.assertEqual(
            {
                nav.item(j).text()
                for j in range(nav.count())
                if not nav.item(j).isHidden()
            },
            expected,
        )
        page = self.select("Stepper")
        self.assertEqual(self.lab.title.text(), "MudBlazor")
        self.press("Next")
        self.assertTrue(any("Review" in w.text() for w in page.findChildren(QLabel)))
        self.press("Back")
        self.assertTrue(any("Select" in w.text() for w in page.findChildren(QLabel)))
        page = self.select("Cascader")
        self.assertEqual(self.lab.title.text(), "Ant Design")
        from PySide6.QtWidgets import QComboBox

        group, file = page.findChildren(QComboBox)[:2]
        group.setCurrentText("Data")
        self.assertEqual(file.currentText(), "Readings.csv")

    def test_narrow_search_reveals_the_matching_card(self):
        self.lab.resize(730, 600)
        page = self.select("Blueprint")
        self.select("Callout")
        from PySide6.QtWidgets import QFrame

        callout = next(
            card
            for card in page.findChildren(QFrame, "example")
            if card.accessibleName() == "Callout"
        )
        self.assertTrue(
            page.viewport()
            .rect()
            .contains(callout.mapTo(page.viewport(), callout.rect().center()))
        )
        self.select("missing example")
        self.assertTrue(
            any(
                w.isVisible() and w.text() == "No Matches"
                for w in self.lab.findChildren(QLabel)
            )
        )
        self.select("Recharts")
        self.assertEqual(self.lab.title.text(), "Recharts")

    def test_sidebar_jumps_to_components_and_opens_matching_preview_tools(self):
        self.lab.resize(730, 630)
        page = self.select("Blueprint")
        menu = self.lab.nav.parentWidget().findChild(QListWidget, "tools")
        self.assertIsNotNone(menu)
        self.assertEqual(menu.item(3).text(), "Callout")
        menu.setCurrentRow(3)
        self.app.processEvents()
        self.assertGreater(page.verticalScrollBar().value(), 0)
        self.lab.library.setCurrentText("QuickView Screens")
        self.select("Magnifier")
        self.assertEqual(self.lab.surface.study, "Magnifier")
        menu.setCurrentRow(2)
        self.assertEqual(self.lab.surface.study, "Palette")
        self.select("Box Plot")
        self.assertEqual(self.lab.surface.study, "Box Plot")
        self.lab.library.setCurrentText("Motion Studies")
        self.assertFalse(menu.isVisible())

    def test_pointer_inside_a_chart_segment_selects_that_file(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        for title in ("Category Bar", "Radial Bar"):
            page = self.select(title)
            plot = next(
                w for w in page.findChildren(QSlider) if w.accessibleName() == title
            )
            plot.setValue(3)
            if title == "Category Bar":
                # First segment spans 1,180 of the folder's 4,096 MB.
                point = QPoint(8 + int((plot.width() - 16) * 0.28), plot.height() // 2)
            else:
                point = QPoint(
                    plot.width() // 2,
                    plot.height() // 2 + round((plot.height() - 16) * 0.45),
                )
            QTest.mouseClick(plot, Qt.LeftButton, pos=point)
            self.assertEqual(plot.value(), 0, title)

    def test_search_ignores_brand_spacing_and_png_uses_a_filename(self):
        from unittest.mock import patch

        from PySide6.QtWidgets import QFileDialog

        self.select("magicui")
        self.assertEqual(self.lab.title.text(), "Magic UI")
        self.select("shadcn")
        with patch.object(
            QFileDialog, "getSaveFileName", return_value=("", "")
        ) as save:
            self.lab.capture()
        self.assertEqual(save.call_args.args[2], "shadcn-ui.png")

    def test_live_preview_uses_the_relevant_sample(self):
        from unittest.mock import patch

        from PySide6.QtCore import QProcess

        for library, sample in (
            ("Recharts", "Readings.csv"),
            ("PyHuskarUI", "Twilight.png"),
            ("Blueprint", "Inventory.csv"),
            ("BoardUI", "Survey.json"),
        ):
            self.select(library)
            with patch.object(
                QProcess, "startDetached", return_value=(True, 12)
            ) as launch:
                next(
                    b
                    for b in self.lab.findChildren(QPushButton)
                    if b.text() == "Live Preview"
                ).click()
                _program, args = launch.call_args.args
                self.assertTrue(args[0].endswith("/scripts/playground_live.py"))
                self.assertEqual(args[1:3], ["--sample", sample])
                if library == "BoardUI":
                    self.assertEqual(args[3:], ["--chart", "Stage Bars"])

    def test_audio_tools_extend_one_player_and_keep_the_playhead(self):
        from qv.media.tools import AlbumArt, Analysis, Timeline
        from qv.preview.controls import SeekSlider

        self.lab.library.setCurrentText("QuickView Screens")
        page = self.select("Media Preview")
        for mode in ("Play", "Streams", "Spectrogram"):
            self.assertIn(mode, page.available_modes)
        self.assertTrue(page.findChild(AlbumArt).isVisible())
        self.assertTrue(page.findChild(Timeline).isVisible())
        slider = page.findChild(SeekSlider)
        self.assertFalse(slider.isVisible())
        slider.setValue(17800)
        page.inspector.findChild(QPushButton, "addCue").click()
        self.select("Spectrogram")
        self.assertIs(self.lab.surface, page)
        self.assertTrue(page.findChild(Analysis).isVisible())
        self.assertEqual(slider.value(), 17800)
        self.select("Cue Points")
        self.assertTrue(page.findChild(AlbumArt).isVisible())
        self.assertIn("0:17.8", [b.text() for b in page.findChildren(QPushButton)])
        self.lab.current.click()
        self.app.processEvents()
        self.assertTrue(self.lab.surface.findChild(AlbumArt).isVisible())
        self.assertTrue(self.lab.surface.findChild(Timeline).isVisible())
        self.assertIsNone(self.lab.surface.findChild(QPushButton, "addCue"))

    def test_data_preview_updates_file_details_from_the_heatmap_and_trace(self):
        from unittest.mock import patch

        from PySide6.QtCore import QProcess
        from PySide6.QtTest import QTest

        from qv.preview.data_views import SeriesChart

        self.lab.library.setCurrentText("QuickView Screens")
        page = self.select("Data Preview")
        self.assertEqual(self.lab.title.text(), "Data Preview")
        chart = page.findChild(SeriesChart)
        self.assertEqual(chart.kind.currentText(), "Heatmap")
        QTest.keyClick(chart, Qt.Key_Right)
        self.assertEqual(page.findChild(QTableWidget).currentRow(), 1)
        self.assertIn(
            "Session.wav", [w.text() for w in page.inspector.findChildren(QLabel)]
        )
        trace = page.inspector.findChild(QSlider, "columnTrace")
        QTest.keyClick(trace, Qt.Key_End)
        self.assertEqual(page.findChild(QTableWidget).currentRow(), 7)
        self.assertIn(
            "Route.json", [w.text() for w in page.inspector.findChildren(QLabel)]
        )
        self.lab.study.setCurrentRow(1)
        self.assertEqual(self.lab.surface.findChild(QTableWidget).currentRow(), 7)
        with patch.object(QProcess, "startDetached", return_value=(True, 12)) as launch:
            self.lab.launch_live()
            self.assertEqual(
                launch.call_args.args[1][1:],
                ["--sample", "Inventory.csv", "--chart", "Area"],
            )

    def test_watermark_has_a_live_canvas_for_colour_and_text(self):
        page = self.select("Watermark")
        canvas = page.findChild(QLabel, "watermarkPreview")
        self.assertIsNotNone(canvas)
        original = canvas.pixmap().toImage()
        self.press("Rose")
        pink = canvas.pixmap().toImage()
        self.assertNotEqual(original, pink)
        page.findChild(QLineEdit).clear()
        self.assertNotEqual(pink, canvas.pixmap().toImage())

    def test_blueprint_shows_filtered_file_type_shares(self):
        page = self.select("Blueprint")
        ring = page.findChild(QLabel, "inventoryShare")
        self.assertIsNotNone(ring)
        self.press("Audio")
        self.assertEqual(ring.text(), "48%")
        page.findChild(QSpinBox).setValue(1200)
        self.assertEqual(ring.text(), "0%")
