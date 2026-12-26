"""End-to-end controls for tabular data and offline graphics."""

import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStyleOptionViewItem,
    QTableView,
)

from qv.app import window as q
from qv.desktop import config
from qv.documents import extra_formats
from qv.rendering import renderers
from tests.documents.test_expanded_previews import read
from tests.support.qt import Job, app


class DataViews(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        jobs = patch.object(q, "SandboxJob", Job)
        jobs.start()
        self.addCleanup(jobs.stop)
        self.w = q.QuickView()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.dismiss)

    def preview(self, name, data):
        path = self.root / name
        if isinstance(data, str):
            path.write_text(data)
        elif data is not None:
            path.write_bytes(data)
        self.w.show_files([str(path)])
        request = self.w._render_job.request
        with path.open("rb") as f:
            if request["op"] == "csv":
                doc = renderers.delimited_table(f.fileno(), name)
            elif request["op"] == "json":
                doc = renderers.json_tree(f.fileno(), name=name)
            else:
                doc = extra_formats.decode(f.fileno(), request)
        self.w._render_job.frame(json.dumps(doc).encode())
        app.processEvents()
        return self.w._shell

    def test_structured_selection_shows_numeric_siblings_and_document_ratio(self):
        shell = self.preview("counts.json", "[7, 1, 3, null, true]")
        tree = self.w._json_tree
        root = tree.topLevelItem(0)
        tree.setCurrentItem(root.child(0))
        app.processEvents()
        inspector = shell.inspector
        labels = [label.text() for label in inspector.findChildren(q.QLabel)]
        for expected in ("min 1 · avg 2 · max 3", "Null Ratio", "16.7%", "50.0%"):
            self.assertIn(expected, labels)
        self.assertEqual(root.child(0).foreground(1).color().name(), "#febb02")
        number = next(b for b in inspector.findChildren(QPushButton) if b.accessibleName() == "Number")
        self.assertTrue(number.isChecked())
        number.click()
        self.assertIs(tree.currentItem(), root.child(1))
        self.assertTrue(number.isChecked())
        tree.setCurrentItem(root.child(3))
        self.assertFalse(number.isChecked())
        chart = inspector.findChild(q.QLabel, "valueTypes")
        from PySide6.QtTest import QTest
        QTest.mouseClick(chart, Qt.LeftButton, pos=q.QPoint(chart.width()-9, chart.height()//2))
        self.assertEqual(tree.currentItem().text(2), "Number")
        self.assertEqual(chart.text(), "50.0%")

    def test_selection_path_navigates_ancestors_and_copies_exact_keys(self):
        self.addCleanup(app.clipboard().clear)
        shell = self.preview("one.json", '{"town":[{"a.b":7}]}')
        tree = self.w._json_tree
        parent = tree.topLevelItem(0).child(0).child(0)
        tree.setCurrentItem(parent.child(0))
        app.processEvents()
        buttons = {b.accessibleName(): b for b in shell.inspector.findChildren(QPushButton)}
        buttons["Copy JSONPath"].click()
        self.assertEqual(app.clipboard().text(), '$.town[0]["a.b"]')
        buttons["Go to [0]"].click()
        self.assertIs(tree.currentItem(), parent)

    def test_json_and_toml_key_navigation_and_selection_actions(self):
        for name, text in (("example.json", '{"app":{"port":22},"other":{"port":23}}'),
                           ("example.toml", "[app]\nport = 22\n[other]\nport = 23")):
            shell = self.preview(name, text)
            inspector = shell.inspector
            find = inspector.findChild(QLineEdit, "keySearch")
            self.assertIsNotNone(find)
            find.setText("port")
            for value in ("22", "23", "22"):
                find.returnPressed.emit()
                app.processEvents()
                self.assertEqual(self.w._json_tree.currentItem().text(1), value)
                buttons = {b.text(): b for b in inspector.findChildren(QPushButton) if b.isVisible()}
                buttons["Copy Key"].click()
                self.assertEqual(app.clipboard().text(), "port")
                buttons["Copy Value"].click()
                self.assertEqual(app.clipboard().text(), value)

    def test_table_breakdown_counts_real_nulls_and_indexes(self):
        path = self.root / "data.db"
        db = sqlite3.connect(path)
        db.executescript("""
            CREATE TABLE a (id INTEGER PRIMARY KEY, tag TEXT, note TEXT);
            CREATE INDEX by_tag ON a(tag);
            INSERT INTO a VALUES (1, 'NULL', null), (2, 'item', 'ok');
            CREATE TABLE "b""q" (value INTEGER);
        """)
        db.close()
        shell = self.preview(path.name, None)
        labels = [label.text() for label in shell.inspector.findChildren(q.QLabel)]
        self.assertIn("2 of 3", labels)
        self.assertIn("1 of 6", labels)
        self.assertIn("Indexed 66.7%", labels)
        self.assertIn("Unindexed 33.3%", labels)
        sections = {button.accessibleName(): button for button in shell.inspector.findChildren(QPushButton, "inspHead")}
        bounds = shell.inspector.findChild(QLineEdit, "rangeMinimum")
        shell.set_side_width(250)
        shell.window().show()
        app.processEvents()
        self.assertEqual(shell.inspector.horizontalScrollBar().maximum(), 0)
        self.assertFalse(bounds.isVisibleTo(shell.inspector))  # starts closed
        self.assertTrue(sections["Tables"].isChecked())
        self.assertIsNotNone(shell.inspector.findChild(q.views.StackBar))
        target = next(b for b in shell.inspector.findChildren(QPushButton) if b.accessibleName() == 'b"q')
        target.click()
        self.assertEqual(self.w._render_job.request["table"], 'b"q')

    def test_settings(self):
        from qv.app.settings import Settings

        cfg = self.root / "quickview.ini"
        cfg.write_text(
            "[data]\ndata_numbers=scientific\ndata_page_size=999\ndata_freeze=2\nmodel_light=daylight\n"
        )
        opts = config.load(str(cfg))
        self.assertEqual(opts["data_page_size"], 250)
        self.assertEqual(opts["data_colours"], "amber")
        self.assertEqual(opts["data_numbers"], "scientific")
        dlg = Settings()
        self.addCleanup(dlg.deleteLater)
        for key in (
            "data_numbers",
            "data_page_size",
            "data_freeze",
            "data_depth",
            "data_colours",
            "data_view",
            "model_background",
            "model_light",
            "route_colours",
        ):
            self.assertIn(key, dlg.fields)

    def test_database_pages_and_diagram(self):
        path = self.root / "music.sqlite"
        db = sqlite3.connect(path)
        db.executescript("""create table artists(id integer primary key);
        create table tracks("artist ID" integer references artists(id));""")
        db.executemany("insert into artists values (?)", [(n,) for n in range(26)])
        db.commit()
        db.close()
        with patch.dict(q.SETTINGS, data_page_size=25):
            shell = self.preview(path.name, None)
            tabs = shell.body()
            self.assertEqual(tabs.widget(0).rowCount(), 25)
            self.assertEqual(tabs.widget(0).itemDelegate().colour, "#febb02")
            title = [tabs.tabText(i) for i in range(tabs.count())]
            self.assertIn("Relationships", title)
            chart = tabs.widget(title.index("Relationships"))
            self.assertIn("tracks.artist ID", chart.accessibleDescription())
            self.assertIsNotNone(chart.grab())
            next(
                b for b in shell.findChildren(QPushButton, "databasePager") if b.text() == "Next"
            ).click()
            self.assertEqual(self.w._render_job.request["table"], "artists")
            with path.open("rb") as f:
                page = extra_formats.decode(f.fileno(), self.w._render_job.request)
            self.assertEqual(page["rows"], [["25"]])

    def test_sqlite_schema_jumps_and_copies_only_metadata(self):
        self.addCleanup(app.clipboard().clear)
        path = self.root / "catalog.db"
        db = sqlite3.connect(path)
        db.executescript("""
            CREATE TABLE albums(id INTEGER PRIMARY KEY, artist INTEGER REFERENCES artists(id), title TEXT);
            CREATE TABLE artists(id INTEGER PRIMARY KEY);
            INSERT INTO albums VALUES(1, 2, 'Private Title');
        """)
        db.close()
        shell = self.preview(path.name, None)
        tabs = shell.body()
        table = tabs.widget(0)
        headings = [b.accessibleName() for b in shell.inspector.findChildren(QPushButton, "inspHead")]
        self.assertNotIn("Columns", headings)
        self.assertIn("Schema", headings)
        self.assertIn("Relationships", headings)
        labels = [label.text() for label in shell.inspector.findChildren(q.QLabel)]
        self.assertIn("Primary Key", labels)
        self.assertIn("Foreign Key", labels)
        buttons = {b.accessibleName(): b for b in shell.inspector.findChildren(QPushButton)}
        table.hideColumn(1)
        tabs.setCurrentIndex(1)
        buttons["Go to artist"].click()
        self.assertEqual(tabs.currentIndex(), 0)
        self.assertFalse(table.isColumnHidden(1))
        self.assertEqual(table.currentColumn(), 1)
        buttons["Copy Schema"].click()
        self.assertIn("id\tINTEGER · Primary Key", app.clipboard().text())
        self.assertNotIn("Private Title", app.clipboard().text())
        buttons["Copy Relationships"].click()
        self.assertEqual(app.clipboard().text(), "albums.artist → artists.id")
        buttons["View Relationships"].click()
        self.assertEqual(tabs.tabText(tabs.currentIndex()), "Relationships")
        shell.setFixedSize(950, 650)
        app.processEvents()
        point = tabs.mapTo(shell, q.QPoint(tabs.width() - 8, 9))
        self.assertEqual(shell.grab().toImage().pixelColor(point), q.QColor(shell.theme["surface"]))

    def test_sqlite_empty_table_still_has_schema(self):
        path = self.root / "empty.db"
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE names(name TEXT)")
        db.close()
        shell = self.preview(path.name, None)
        labels = [label.text() for label in shell.inspector.findChildren(q.QLabel)]
        self.assertIn("This table is empty.", labels)
        self.assertIn("No foreign keys in this snapshot.", labels)
        buttons = {b.accessibleName() for b in shell.inspector.findChildren(QPushButton)}
        self.assertIn("Copy Schema", buttons)
        self.assertNotIn("Copy Relationships", buttons)

    def test_csv_display_does_not_change_originals(self):
        source = "count,place,code\n1000,Home,A\n2000,,B\n3000,Away,C\n"
        with patch.dict(
            q.SETTINGS, data_numbers="grouped", data_colours="blue", data_freeze=1
        ):
            shell = self.preview("values.csv", source)
            table = shell.body()
            self.assertEqual(table.item(0, 0).text(), "1000")
            options = []

            def display(row, col):
                style = QStyleOptionViewItem()
                table.itemDelegate().initStyleOption(
                    style, table.model().index(row, col)
                )
                options.append(style)
                return style

            self.assertEqual(display(0, 0).text, "1,000")
            self.assertEqual(display(0, 0).backgroundBrush.color().name(), "#399ae8")
            self.assertNotEqual(
                display(0, 0).backgroundBrush, display(2, 0).backgroundBrush
            )
            self.assertNotEqual(
                display(1, 1).backgroundBrush, display(0, 1).backgroundBrush
            )
            frozen = table.findChild(QTableView, "frozenColumns")
            self.assertIs(frozen.model(), table.model())
            self.assertTrue(frozen.isColumnHidden(1))
            self.assertFalse(frozen.isHidden())
            shell.findChild(QSpinBox, "freezeCount").setValue(0)
            self.assertTrue(frozen.isHidden())
            lower = shell.findChild(QLineEdit, "rangeMinimum")
            lower.setText("2000")
            self.assertEqual(display(0, 0).backgroundBrush.style(), Qt.NoBrush)
            self.assertEqual(sum(shell.findChild(q.QWidget, "histogram").counts), 3)
            shell.findChild(QPushButton, "splitSource").click()
            self.assertEqual(
                shell.findChild(QPlainTextEdit, "dataSource").toPlainText(), source
            )
            self.assertIn(
                "Copy Column",
                [
                    label
                    for group in self.w._file_actions(self.w.current_path)
                    for label, _ in group
                ],
            )

    def test_split_depth_and_navigation(self):
        with patch.dict(q.SETTINGS, data_view="split", data_depth="on"):
            shell = self.preview("app.yaml", "root:\n  id: 7\n")
            self.assertIn(
                "id: 7", shell.findChild(QPlainTextEdit, "dataSource").toPlainText()
            )
            item = self.w._json_tree.topLevelItem(0).child(0)
            self.assertNotEqual(item.foreground(0), item.child(0).foreground(0))
            shell.findChild(QPushButton, "splitSource").click()
            self.assertFalse(shell.findChild(QPlainTextEdit, "dataSource").isVisible())

    def test_copy_confirmation_follows_the_current_selector(self):
        from PySide6.QtTest import QTest

        self.addCleanup(app.clipboard().clear)
        shell = self.preview("one.json", '{"town":"Bright"}')
        button = shell.inspector.findChild(QPushButton, "inspCopy")
        normal = button.icon().cacheKey()
        button.click()
        self.assertEqual(app.clipboard().text(), "$")
        self.assertNotEqual(button.icon().cacheKey(), normal)
        self.assertEqual(button.accessibleDescription(), "Copied")
        QTest.qWait(1250)
        self.assertEqual(button.icon().cacheKey(), normal)
        self.assertEqual(button.accessibleDescription(), "")

    def test_ranked_values_jump_to_exact_matches_and_wrap(self):
        prefix = "A" * 60
        site = prefix + "East"
        shell = self.preview("sites.csv", f"Site,ID\n{prefix}West,1\n{site},2\n{site},3\n")
        table = shell.body()
        buttons = [b for b in shell.inspector.findChildren(QPushButton) if b.accessibleName() == site]
        self.assertEqual(len(buttons), 1)
        for row in (1, 2, 1):
            buttons[0].click()
            app.processEvents()
            self.assertEqual(table.currentRow(), row)
            self.assertEqual(table.currentItem().text(), site)
        table.setRowHidden(2, True)
        buttons[0].click()
        self.assertEqual(table.currentRow(), 1)

    def test_numeric_column_scrubs_visible_rows_from_the_sidebar(self):
        from PySide6.QtTest import QTest

        from qv.preview.file_tools import filter_rows

        shell = self.preview("scores.csv","Score,Group\n4,Blue\n8,Red\n6,Blue\n")
        table = shell.body()
        trace = shell.inspector.findChild(q.QWidget, "columnTrace")
        self.assertIsNotNone(trace)
        QTest.keyClick(trace, Qt.Key_Right)
        self.assertEqual(table.currentRow(), 1)
        self.assertIn("Row 2", trace.accessibleDescription())
        filter_rows(table, "Blue")
        QTest.keyClick(trace, Qt.Key_End)
        self.assertEqual(table.currentRow(), 2)
        QTest.keyClick(trace, Qt.Key_Left)
        self.assertEqual(table.currentRow(), 0)
        filter_rows(table, "no match")
        self.assertIn("No Rows", trace.accessibleDescription())
        filter_rows(table, "")
        table.setCurrentCell(2,0)
        self.assertIn("Row 3", trace.accessibleDescription())

    def test_chart_tracks_the_visible_rows_and_navigates_the_table(self):
        from PySide6.QtTest import QTest

        from qv.preview.file_tools import filter_rows

        shell = self.preview("readings.tsv", "Site\tDepth\tTemp\nA\t2\t-5\nB\t3\t\nA\t4\t6\n")
        self.assertIn("Chart", shell.available_modes)
        table = shell.body()
        shell.activate_mode("Chart")
        app.processEvents()
        chart = shell.findChild(q.QWidget, "seriesChart")
        self.assertTrue(chart.isVisible())
        split = chart.parentWidget()
        self.assertIsInstance(split, QSplitter)
        self.assertEqual(split.orientation(), Qt.Vertical)
        self.assertIs(split.widget(0), table)
        self.assertFalse(split.childrenCollapsible())
        split.setSizes([150, 350])
        self.assertGreater(chart.height(), table.height())
        series, style = chart.findChildren(QComboBox)
        self.assertEqual([series.itemText(i) for i in range(series.count())], ["Depth", "Temp"])
        series.setCurrentIndex(1)
        self.assertIn("-5", chart.accessibleDescription())
        self.assertEqual(table.currentColumn(), 2)
        QTest.keyClick(chart, Qt.Key_Right)
        self.assertIn("Missing", chart.accessibleDescription())
        self.assertEqual((table.currentRow(), table.currentColumn()), (1, 2))
        bars = chart.grab().toImage()
        style.setCurrentText("Area")
        self.assertNotEqual(chart.grab().toImage(), bars)
        shell.findChild(QPushButton, "splitSource").click()
        self.assertTrue(chart.isVisible())
        self.assertIs(split.widget(1), chart)
        self.assertIs(split.widget(0).widget(0), table)
        filter_rows(table, "A")
        app.processEvents()
        QTest.mouseClick(chart, Qt.LeftButton, pos=chart.rect().bottomRight() - q.QPoint(16, 30))
        self.assertEqual(table.currentRow(), 2)
        QTest.keyClick(chart, Qt.Key_Left)
        self.assertEqual(table.currentRow(), 0)
        table.setCurrentCell(0, 1)
        self.assertEqual(series.currentText(), "Depth")
        filter_rows(table, "not found")
        app.processEvents()
        self.assertIn("No Rows", chart.accessibleDescription())
        shell.activate_mode("Table")
        self.assertFalse(chart.isVisible())
        self.assertTrue(table.isVisible())
        self.assertTrue(shell.findChild(QPlainTextEdit, "dataSource").isVisible())
        self.assertNotIn("Chart", self.preview("notes.csv", "Name,Place\nA,North\nB,South\n").available_modes)

    def test_inspector_navigates_collapsed_values_and_depth(self):
        shell = self.preview("items.json", '{"first":{"n":1},"second":[2]}')
        tree = self.w._json_tree
        tree.collapseAll()
        for label, text in (("Number", "1"), ("Number", "2"), ("Number", "1"), ("Level 0", None)):
            button = next(b for b in shell.inspector.findChildren(QPushButton) if b.accessibleName() == label)
            button.click()
            if text:
                self.assertEqual(tree.currentItem().text(1), text)
                self.assertTrue(tree.currentItem().parent().isExpanded())
            else:
                self.assertEqual(tree.currentItem(), tree.topLevelItem(0))

    def test_parquet_density_resizes_existing_rows(self):
        path = self.root / "inventory.parquet"
        path.touch()
        self.w.show_files([str(path)])
        self.w._render_job.frame(json.dumps({
            "kind": "Parquet", "headers": ["Place", "Score"], "rows": [["West", "42"]]
        }).encode())
        shell = self.w._shell
        table = shell.body()
        buttons = {b.text(): b for b in shell.inspector.findChildren(QPushButton)}
        buttons["Compact"].click()
        compact = table.rowHeight(0)
        buttons["Large"].click()
        self.assertGreater(table.rowHeight(0), compact)

    def test_table_density_and_visibility_survive_column_changes(self):
        shell = self.preview("table.csv", "Place,Score,Note\nWest,42,Good\nEast,23,Fair\n")
        table = shell.body()
        before = table.rowHeight(0)
        next(b for b in shell.inspector.findChildren(QPushButton) if b.text() == "Compact").click()
        self.assertLess(table.rowHeight(0), before)
        self.assertEqual(table.rowHeight(0), table.frozen.verticalHeader().defaultSectionSize())
        chooser = next(b for b in shell.inspector.findChildren(QPushButton) if b.text() == "Columns")
        chooser.menu().aboutToShow.emit()
        chooser.menu().actions()[2].trigger()
        self.assertTrue(table.isColumnHidden(2))
        table.setCurrentCell(1, 1)
        app.sendPostedEvents(None, q.QEvent.DeferredDelete)
        self.assertTrue(table.isColumnHidden(2))
        self.assertEqual(table.currentItem().text(), "23")
        self.assertTrue(next(b for b in shell.inspector.findChildren(QPushButton) if b.text() == "Compact").isChecked())

    def test_column_shares_and_frequency_bars_stay_with_their_values(self):
        shell = self.preview("sites.csv", "Site,ID\nParis,1\n,2\nParis,3\n")
        panel = shell.inspector
        labels = {label.text() for label in panel.findChildren(q.QLabel)}
        self.assertTrue({"Filled 66.7%", "Empty 33.3%"} <= labels)
        paris = next(b for b in panel.findChildren(QPushButton) if b.accessibleName() == "Paris")
        self.assertIsNotNone(paris.findChild(q.views.Bar))
        shell.set_side_width(250)
        app.processEvents()
        self.assertEqual(panel.horizontalScrollBar().maximum(), 0)

    def test_distribution_uses_the_fire_ramp_for_ranked_values(self):
        shell = self.preview("sites.csv", "Site,ID\nParis,1\nRome,2\nParis,3\nBerlin,4\n")
        bars = shell.inspector.findChild(q.QWidget, "distributionBars").findChildren(q.views.Bar)
        self.assertGreaterEqual(len({b._colour.name() for b in bars}), 3)

    def test_json_legend_adapts_to_sidebar_width(self):
        shell = self.preview("values.json", '{"items":[1,true,null,"test"]}')
        panel = shell.inspector
        chart = panel.findChild(q.QLabel, "valueTypes")
        shell.set_side_width(350)
        app.processEvents()
        self.assertGreaterEqual(chart.width(), 100)
        shell.set_side_width(250)
        app.processEvents()
        self.assertLess(chart.width(), 100)
        self.assertGreater(chart.x(), chart.buttons[0].parentWidget().width())
        self.assertEqual(panel.horizontalScrollBar().maximum(), 0)

    def test_json_breakdown_counts_every_type(self):
        shell = self.preview("types.json", '{"samples":[1,2,true,null]}')
        chart = shell.inspector.findChild(q.QWidget, "valueTypes")
        self.assertIsNotNone(chart)
        self.assertIn("6 nodes", chart.accessibleName())
        self.assertIn("Number 2", chart.accessibleDescription())
        self.assertIn("33.3%", chart.accessibleDescription())
        self.assertFalse(chart.grab().isNull())
        bars = shell.inspector.findChildren(q.views.Bar)
        self.assertTrue(any("Level 2" in b.accessibleName() and "4" in b.accessibleName() for b in bars))

    def test_json_type_colours_survive_missing_types(self):
        def number_colour(data):
            shell = self.preview("types.json", data)
            chart = shell.inspector.findChild(q.QWidget, "valueTypes")
            return chart.parts[-1][1]

        self.assertEqual(number_colour('{"x": 2, "y": 3}'), number_colour('{"x": ["a", 2]}'))

    def test_translation_progress(self):
        data = {
            "strings": {
                "One": {
                    "localizations": {"fr": {"stringUnit": {"state": "translated"}}}
                },
                "Two": {},
            }
        }
        shell = self.preview("demo.xcstrings", json.dumps(data))
        progress = shell.findChild(QProgressBar)
        self.assertEqual((progress.value(), progress.maximum()), (1, 2))

    def test_har_phases_do_not_repeat_tls_or_expose_secrets(self):
        entry = {
            "request": {
                "url": "https://u:private@demo.example/a?token=private",
                "method": "GET",
            },
            "response": {"status": 200},
            "startedDateTime": "2026-01-01T00:00:00Z",
            "time": 80,
            "timings": {"connect": 25, "ssl": 10, "wait": 55},
        }
        shell = self.preview("demo.har", json.dumps({"log": {"entries": [entry]}}))
        bar = shell.body().widget(0)
        self.assertNotIn("private", bar.topLevelItem(0).text(2))
        self.assertTrue(bar.topLevelItem(0).isExpanded())
        self.assertIn("TLS", bar.topLevelItem(0).child(0).text(0))
        self.assertIn("15 ms", bar.topLevelItem(0).child(0).text(0))
        self.assertFalse(bar.grab().isNull())

    def test_gettext_large_catalog(self):
        try:
            import polib
        except ImportError:
            self.skipTest("polib unavailable")
        self.assertTrue(polib)
        shell = self.preview(
            "large.po", "".join(f'msgid "Item {i}"\nmsgstr ""\n\n' for i in range(1050))
        )
        self.assertIsNotNone(shell.body())
        self.assertIn(
            "rows".title(),
            [label.text() for label in shell.inspector.findChildren(q.QLabel)],
        )
        self.assertEqual(shell.findChild(QProgressBar).value(), 0)

    def test_parquet_page_limit(self):
        try:
            import duckdb
        except ImportError:
            self.skipTest("duckdb unavailable")
        path = self.root / "test.parquet"
        with duckdb.connect() as db:
            db.execute(
                "COPY (SELECT * FROM range(101)) TO ? (FORMAT parquet)", [str(path)]
            )
        page = read(path.name, path.read_bytes(), page_size=25, page=2)
        self.assertEqual(page["rows"][0], ["50"])
        self.assertEqual(len(page["rows"]), 25)

    def test_elevation_colour_follows_preference_and_respects_gaps(self):
        import base64

        from PIL import Image

        source = (
            "<gpx><trk><trkseg>"
            + "".join(
                f'<trkpt lat="1" lon="{i}"><ele>{i * 100}</ele></trkpt>'
                for i in range(3)
            )
            + "</trkseg></trk></gpx>"
        )

        def colours(mode):
            doc = read("walk.gpx", source, route_colours=mode)
            with Image.open(io.BytesIO(base64.b64decode(doc["image_b64"]))) as img:
                return img.getpixel((320, 320)), img.getpixel((880, 320))

        left, right = colours("elevation")
        self.assertNotEqual(left, right)
        left, right = colours("solid")
        self.assertEqual(left, right)

    def test_model_controls_and_material_inspection(self):
        with patch.dict(q.SETTINGS, model_light="daylight", model_background="ivory"):
            shell = self.preview(
                "model.obj", "usemtl Lacquer\nv 0 0 0\nv 2 0 0\nv 0 1 0\nf 1 2 3\n"
            )
            mesh = shell.body()
            self.assertEqual(
                mesh.grab().toImage().pixelColor(5, 5), q.QColor("#faf6ed")
            )
            light = shell.findChild(QComboBox, "modelLight")
            self.assertEqual(light.currentData(), "daylight")
            first = mesh.grab().toImage()
            light.setCurrentIndex(light.findData("unlit"))
            self.assertNotEqual(first, mesh.grab().toImage())
            picker = shell.findChild(QComboBox, "materialPicker")
            self.assertIn("Lacquer", picker.currentText())

    @unittest.skipUnless(Path("/usr/bin/assimp").exists(), "Assimp unavailable")
    def test_embedded_gltf_texture(self):
        import base64
        import struct

        from PIL import Image

        raw = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
        png = io.BytesIO()
        Image.new("RGB", (6, 5), "#ac1306").save(png, format="PNG")
        model = {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": [{"mesh": 0}],
            "meshes": [
                {"primitives": [{"attributes": {"POSITION": 0}, "material": 0}]}
            ],
            "materials": [
                {
                    "name": "Oak",
                    "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}},
                }
            ],
            "buffers": [
                {
                    "byteLength": 36,
                    "uri": "data:application/octet-stream;base64,"
                    + base64.b64encode(raw).decode(),
                }
            ],
            "bufferViews": [{"buffer": 0, "byteLength": 36}],
            "accessors": [
                {
                    "bufferView": 0,
                    "componentType": 5126,
                    "count": 3,
                    "type": "VEC3",
                    "min": [0, 0, 0],
                    "max": [1, 1, 0],
                }
            ],
            "textures": [{"source": 0}],
            "images": [
                {
                    "uri": "data:image/png;base64,"
                    + base64.b64encode(png.getvalue()).decode()
                }
            ],
        }
        shell = self.preview("chair.gltf", json.dumps(model))
        texture = shell.findChild(q.QLabel, "textureSample")
        self.assertIsNotNone(texture)
        self.assertEqual(
            texture.pixmap().toImage().pixelColor(0, 0), q.QColor("#ac1306")
        )

    def test_blank_har_needs_intentional_source_reveal(self):
        with patch.dict(q.SETTINGS, data_view="split"):
            shell = self.preview(
                "none.har", '{"log":{"entries":[], "comment":"confidential"}}'
            )
            self.assertIsNone(shell.findChild(QPlainTextEdit, "dataSource"))

    def test_sort_and_range_on_second_database_column(self):
        path = self.root / "numbers.sqlite"
        db = sqlite3.connect(path)
        db.executescript(
            "create table t(name text,n integer);insert into t values('Anna',10),('Zoe',2)"
        )
        db.close()
        shell = self.preview(path.name, None)
        table = shell.body().widget(0)
        table.setCurrentCell(0, 1)
        next(b for b in shell.inspector.findChildren(QPushButton, "inspHead")
             if b.accessibleName() == "Highlight Range").click()
        self.assertTrue(shell.findChild(QLineEdit, "rangeMinimum").isVisible())
        table.sortItems(1, Qt.AscendingOrder)
        self.assertEqual(table.item(0, 1).text(), "2")

    def test_progress_label_and_split_theme(self):
        shell = self.preview(
            "counts.xcstrings",
            '{"strings":{"One":{"localizations":{"de":{"stringUnit":{"state":"translated"}}}}}}',
        )
        bar = shell.findChild(QProgressBar)
        self.assertIn("1/1", bar.text())
        self.assertEqual(
            shell.findChild(QPushButton, "splitSource").palette().button().color(),
            q.QColor(self.w.theme["btn"]),
        )

    def test_extreme_numbers_still_preview(self):
        shell = self.preview("big.csv", "name,value\nA,1e309\nB,2\nC,-0.1\n")
        self.assertIsNotNone(shell.body())

    def test_distribution_for_text_columns(self):
        shell = self.preview("strings.csv", "animal,quantity\ncat,22\ncat,8\ndog,2\n")
        self.assertIsNotNone(shell.findChild(QPushButton, "distribution"))

    def test_split_label_fits_and_frozen_rows_follow_filters(self):
        from qv.preview.file_tools import filter_rows

        with patch.dict(q.SETTINGS, data_freeze=1, button_labels="text"):
            shell = self.preview("values.csv", "city,n\nLondon,12\nSydney,5\n")
        table = shell.body()
        button = shell.findChild(QPushButton, "splitSource")
        self.assertGreaterEqual(
            button.width(), button.fontMetrics().horizontalAdvance(button.text()) + 14
        )
        filter_rows(table, "Sydney")
        self.assertTrue(table.frozen.isRowHidden(0))
        self.assertFalse(table.frozen.isRowHidden(1))
        filter_rows(table, "")
        self.assertFalse(table.frozen.isRowHidden(0))

    def test_embedded_texture_is_bounded_and_never_resolves_a_path(self):
        import struct

        from PIL import Image

        from qv.documents import mesh_materials

        pixels = io.BytesIO()
        Image.new("RGB", (300, 200), "green").save(pixels, format="PNG")
        raw = pixels.getvalue()
        doc = json.dumps(
            {
                "images": [{"uri": "file:///should-not-open"}, {"bufferView": 0}],
                "buffers": [{"byteLength": len(raw)}],
                "bufferViews": [{"buffer": 0, "byteLength": len(raw)}],
            }
        ).encode()
        glb = (
            struct.pack(
                "<4sIII4s", b"glTF", 2, 28 + len(raw) + len(doc), len(doc), b"JSON"
            )
            + doc
            + struct.pack("<I4s", len(raw), b"BIN\0")
            + raw
        )
        images = mesh_materials.inspect(glb, ".glb")
        self.assertEqual(images[0][1], "External or unavailable")
        self.assertEqual(images[1][1:3], ["300 × 200", 200])
