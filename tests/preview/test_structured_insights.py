"""File-specific inspector controls driven by real, bounded worker output."""

import importlib.util
import io
import json
import struct
import unittest
import zipfile
from unittest.mock import patch

from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTreeWidget,
)

from qv.app import window as q
from qv.documents import structured
from qv.preview import views
from qv.rendering import renderers
from tests.documents.test_expanded_previews import package, read
from tests.preview import test_data_views
from tests.support.qt import app


def npy(dtype, shape, payload, fortran=False):
    header = repr({"descr": dtype, "shape": shape, "fortran_order": fortran}).encode() + b"\n"
    return b"\x93NUMPY\x01\x00" + len(header).to_bytes(2, "little") + header + payload


class StructuredInsights(unittest.TestCase):
    setUp = test_data_views.DataViews.setUp
    preview = test_data_views.DataViews.preview

    def labels(self, shell):
        return {label.text() for label in shell.inspector.findChildren(QLabel)}

    def test_narrow_header_and_sidebar_keep_controls_in_bounds(self):
        samples = {
            "many.npz": package(**{"array" * 50 + ".npy": npy("|u1", (1,), b"a")}),
            "map.geojson": '{"type":"LineString","coordinates":[[1,2,5],[3,4,25]]}',
            "app.xcstrings": '{"strings":{"key":{"localizations":{"de":{}}}}}',
            "test.har": '{"log":{"entries":[{"startedDateTime":"2026-01-01T00:00:00Z",'
                        '"time":10,"request":{"method":"GET","url":"https://a.test/"},'
                        '"response":{"status":404}}]}}',
        }
        for name, data in samples.items():
            with self.subTest(name=name):
                shell = self.preview(name, data)
                shell.set_side_width(250)
                shell.side_btn.setChecked(True)
                self.w.set_panel_size(520, 500)
                app.processEvents()
                self.assertEqual(shell.inspector.horizontalScrollBar().maximum(), 0)
                self.assertGreater(shell.body().width(), 200)
                for control in shell.bar.findChildren(QPushButton):
                    if control.isVisibleTo(shell):
                        origin = control.mapTo(shell.bar, q.QPoint())
                        self.assertGreaterEqual(origin.x(), 0)
                        self.assertLessEqual(origin.x() + control.width(), shell.bar.width())

    def test_c_order_and_sample_limit(self):
        shell = self.preview("matrix.npy", npy("|u1", (5, 8), bytes(range(40))))
        table = shell.body().widget(0)
        self.assertEqual(table.topLevelItemCount(), 32)
        self.assertEqual(table.topLevelItem(8).text(0), "[1, 0]")
        self.assertEqual(table.topLevelItem(8).text(1), "8")
        self.assertTrue({"5 × 8", "|u1", "C", "32 of 40"} <= self.labels(shell))
        self.assertTrue({"Sample Min", "Sample Mean", "Sample Max", "15.5", "31"} <= self.labels(shell))

    def test_magnitude_scales_signed_finite_values_only(self):
        data = struct.pack("<5d", -8.5, 0, 4.25, float("nan"), float("inf"))
        shell = self.preview("signed.npy", npy("<f8", (5,), data))
        table = shell.body().widget(0)
        self.assertIsInstance(table.itemDelegateForColumn(2), views.MeterDelegate)
        self.assertEqual(table.headerItem().text(2), "Magnitude")
        self.assertEqual([table.topLevelItem(i).data(2, views.FRACTION_ROLE) for i in range(5)],
                         [1.0, 0.0, 0.5, None, None])
        self.assertEqual(table.topLevelItem(0).text(1), "-8.5")
        self.assertEqual(table.topLevelItem(2).text(2), "50%")
        self.assertTrue({"Finite Values", "3 of 5", "-8.5", "4.25"} <= self.labels(shell))

    def test_magnitude_resets_for_zeros_and_boolean_arrays(self):
        member = package(**{
            "zero.npy": npy("|u1", (3,), bytes(3)),
            "bool.npy": npy("|b1", (2,), bytes([0, 1])),
            "large.npy": npy("<u8", (2,), struct.pack("<QQ", 2**63, 2**63 + 1)),
        })
        shell = self.preview("mixed.npz", member)
        picker = shell.inspector.findChild(QComboBox, "arraySelector")
        table = shell.body().widget(0)
        self.assertEqual(table.topLevelItem(0).data(2, views.FRACTION_ROLE), 0)
        picker.setCurrentIndex(1)
        self.assertTrue(table.isColumnHidden(2))
        self.assertFalse(any(label.isVisibleTo(shell) and label.text() == "Sample Mean"
                             for label in shell.inspector.findChildren(QLabel)))
        picker.setCurrentIndex(2)
        self.assertFalse(table.isColumnHidden(2))
        self.assertEqual(table.topLevelItem(1).text(1), str(2**63 + 1))

    def test_empty_sample_explains_empty_array_without_sidebar(self):
        shell = self.preview("empty.npy", npy("|u1", (0, 2), b""))
        table = shell.body().widget(0)
        self.assertEqual(table.headerItem().text(1), "Empty Array")
        self.assertIn("0 of 0", self.labels(shell))

    def test_npz_picker_stops_at_100_arrays_and_handles_scalars(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for i in range(101):
                archive.writestr(f"{i}.npy", npy("|u1", (), bytes([i])))
        shell = self.preview("many.npz", data.getvalue())
        picker = shell.inspector.findChild(QComboBox, "arraySelector")
        self.assertEqual(picker.count(), 100)
        picker.setCurrentIndex(99)
        self.assertEqual(shell.body().widget(0).topLevelItem(0).text(1), "99")

    def test_invalid_second_npz_member_falls_back_before_selection(self):
        for fields in ({"Shape": [2]}, {"Shape": [0], "Sample": [42], "Order": "C", "Data Type": "|u1"},
                       {"Shape": [1], "Sample": [10**400], "Order": "C", "Data Type": "<u8"}):
            with self.subTest(fields=fields):
                path = self.root / "bad.npz"
                path.touch()
                self.w.show_files([str(path)])
                arrays = {"one.npy": {"Shape": [1], "Sample": [3], "Order": "C", "Data Type": "|u1"},
                          "bad.npy": fields}
                doc = renderers._value_tree({"Array Count": 2, "Arrays": arrays}, 20000)
                self.w._render_job.frame(json.dumps({**doc, "format": "NPZ"}).encode())
                self.assertIs(self.w._shell.body(), self.w._json_tree)
                self.assertIsNone(self.w._shell.findChild(QComboBox, "arraySelector"))

    def test_npz_selection_uses_storage_order_and_skips_object_payload(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("data.npy", npy("|u1", (2, 2), bytes(range(4)), True))
            archive.writestr("objects.npy", npy("|O", (4,), b"private"))
        shell = self.preview("values.npz", data.getvalue())
        table = shell.body().widget(0)
        self.assertEqual(table.topLevelItem(1).text(0), "[1, 0]")
        shell.body().setCurrentIndex(1)
        shell.inspector.findChild(QComboBox, "arraySelector").setCurrentIndex(1)
        self.assertIs(shell.body().currentWidget(), table)
        self.assertEqual(table.topLevelItemCount(), 0)
        self.assertEqual(table.headerItem().text(1), "Header Only")
        self.assertTrue({"|O", "Header Only"} <= self.labels(shell))
        self.assertNotIn("private", str(self.labels(shell)))

    def test_selected_route_uses_current_layer_and_elevation(self):
        gpx = """<gpx><trk><name>One</name></trk><trk><name>Two</name><trkseg>
            <trkpt lat="2" lon="1"><ele>5</ele></trkpt>
            <trkpt lat="4" lon="3"><ele>25</ele></trkpt>
            </trkseg></trk></gpx>"""
        kml = """<kml><Placemark><name>One</name></Placemark><Placemark><name>Two</name>
            <LineString><coordinates>1,2,5 3,4,25</coordinates></LineString></Placemark></kml>"""
        tcx = """<TrainingCenterDatabase><Track/><Track><name>Two</name>""" + "".join(
            f"<Trackpoint><Position><LatitudeDegrees>0</LatitudeDegrees>"
            f"<LongitudeDegrees>{lon}</LongitudeDegrees></Position>"
            f"<AltitudeMeters>{height}</AltitudeMeters></Trackpoint>"
            for lon, height in [(0, 5), (0.01, 25)]
        ) + "</Track></TrainingCenterDatabase>"
        for ext, data in (("gpx", gpx), ("kml", kml), ("kmz", package(**{"doc.kml": kml})), ("tcx", tcx)):
            with self.subTest(ext=ext):
                name = "route." + ext
                shell = self.preview(name, data)
                self.assertIn("All Tracks", self.labels(shell))
                shell.bar.findChild(QComboBox, "mapLayer").setCurrentIndex(2)
                job = self.w._render_job
                doc = read(name, data, layer=job.request["layer"])
                job.frame(json.dumps(doc).encode())
                self.assertTrue({"Track", "Two", "Segments", "1", "Ascent", "20 m"}
                                <= self.labels(self.w._shell))

    @unittest.skipUnless(importlib.util.find_spec("shapely"), "Shapely unavailable")
    def test_map_features_and_coordinates(self):
        import sqlite3
        import struct

        shell = self.preview("line.wkt", "LINESTRING (0 0, 0 0.01)")
        self.assertTrue({"Features", "1", "EPSG:4326", "1.11 km"} <= self.labels(shell))
        db = sqlite3.connect(self.root / "routes.gpkg")
        db.executescript("""
            CREATE TABLE gpkg_contents(table_name TEXT, data_type TEXT);
            CREATE TABLE gpkg_geometry_columns(table_name TEXT, column_name TEXT, srs_id INTEGER);
            INSERT INTO gpkg_contents VALUES ('places', 'features');
            INSERT INTO gpkg_geometry_columns VALUES ('places', 'geom', 4326);
            CREATE TABLE places(geom BLOB);
        """)
        with db:
            db.execute("INSERT INTO places VALUES (?)",
                       (struct.pack("<2sBBIBIdd", b"GP", 0, 1, 4326, 1, 1, 5, 3),))
        db.close()
        shell = self.preview("routes.gpkg", None)
        self.assertTrue({"Layer", "places", "Features", "1", "EPSG:4326"} <= self.labels(shell))

    def test_geojson_features_and_elevation(self):
        feature = {"type": "Feature", "geometry": {
            "type": "LineString", "coordinates": [[1, 2, 5], [3, 4, 25]],
        }}
        shell = self.preview("route.geojson", json.dumps({
            "type": "FeatureCollection", "features": [feature, feature],
        }))
        self.assertTrue({"Features", "2", "Segments", "Highest", "25 m", "Ascent", "40 m"}
                        <= self.labels(shell))

    def test_har_status_jumps_cycle_without_revealing_source(self):
        entries = [{
            "startedDateTime": "2026-01-01T00:00:00Z", "time": 10,
            "request": {"method": "GET", "url": "https://x.test/?id=private"},
            "response": {"status": code},
        } for code in (200, 404, 403)]
        with patch.dict(q.SETTINGS, data_view="split"):
            shell = self.preview("capture.har", json.dumps({"log": {"entries": entries}}))
        tabs = shell.body()
        tabs.setCurrentIndex(1)
        jump = next(b for b in shell.inspector.findChildren(QPushButton)
                    if b.accessibleName() == "4xx")
        for status in ("404", "403", "404"):
            jump.click()
            self.assertEqual(tabs.currentIndex(), 0)
            self.assertEqual(tabs.currentWidget().currentItem().text(1), status)
        self.assertIsNone(shell.findChild(QPlainTextEdit, "dataSource"))
        self.assertNotIn("private", str(self.labels(shell)))

    def test_har_omits_non_network_url_payloads(self):
        entries = [{
            "startedDateTime": "2026-01-01T00:00:00Z", "time": 10,
            "request": {"method": "GET", "url": url},
            "response": {"status": 200},
        } for url in ("data:text/plain,private", "file:///private", "blob:https://site/private",
                      "http:private", "https://site/path?private")]
        rows = structured.waterfall({"log": {"entries": entries}})
        self.assertNotIn("private", str(rows))
        self.assertEqual(rows[-1][4], "site/path")

    def test_har_needs_explicit_source_even_with_remembered_mode_or_rule(self):
        self.w._source_kinds.add("json")
        for rule in ("", "*.HAR=Source"):
            with self.subTest(rule=rule), patch.dict(q.SETTINGS, view_rules=rule):
                path = self.root / "network.HAR"
                path.write_text('{"log":{"entries":[]}}')
                self.w.show_files([str(path)])
                self.assertFalse(self.w._showing_source)
                self.assertEqual(self.w._render_job.request["op"], "json")
                self.w._render_job.frame(json.dumps(read("network.har", path.read_bytes())).encode())
                self.w._shell.activate_mode("Source")
                self.assertTrue(self.w._showing_source)
                self.w.toggle_mode()
                self.assertFalse(self.w._showing_source)
                self.assertIn("json", self.w._source_kinds)

    def test_har_worker_failure_requires_explicit_reveal(self):
        for name in ("invalid.har", "large.HAR"):
            with self.subTest(name=name), patch.object(self.w, "show_text") as show_text:
                path = self.root / name
                path.write_text('{"token":"private"')
                self.w.show_files([str(path)])
                if name == "invalid.har":
                    self.w._render_job.frame(json.dumps(read(name, path.read_bytes())).encode())
                else:
                    self.w._render_job.done(False, "too large for the tree view")
                show_text.assert_not_called()
                self.assertIn("sensitive", self.w._shell.body().text())
                self.w._shell.activate_mode("Source")
                show_text.assert_called_once_with(str(path))
                self.assertNotIn("json", self.w._source_kinds)

    def test_no_valid_har_entries_do_not_open_the_raw_tree(self):
        for log in (None, {"entries": []}, {"entries": [{"comment": "private"}]}):
            with self.subTest(log=log), patch.dict(q.SETTINGS, data_view="split"):
                shell = self.preview("bad.har", json.dumps({"log": log, "token": "private"}))
                self.assertFalse(self.w._json_tree.isVisibleTo(shell))
                self.assertIsNone(shell.findChild(QPlainTextEdit, "dataSource"))
                self.assertIn("No requests", shell.body().currentWidget().text())
                shell.body().setCurrentIndex(1)
                self.assertTrue(self.w._json_tree.isVisibleTo(shell))

    def test_har_values_are_only_inspected_in_tree_tab(self):
        shell = self.preview("scalar.har", '"private"')
        self.assertNotIn('"private"', self.labels(shell))
        shell.body().setCurrentIndex(1)
        self.assertIn('"private"', self.labels(shell))
        shell.body().setCurrentIndex(0)
        self.assertFalse(any(label.isVisibleTo(shell) and label.text() == '"private"'
                             for label in shell.inspector.findChildren(QLabel)))

    def test_language_progress_follows_column_and_selector(self):
        catalog = {"strings": {"A": {"localizations": {
            "de": {"stringUnit": {"state": "translated"}},
            "fr": {"stringUnit": {"state": "new"}},
        }}, "B": {}}}
        shell = self.preview("app.xcstrings", json.dumps(catalog))
        bar = shell.inspector.findChild(QProgressBar, "dataProgress")
        selector = shell.inspector.findChild(QComboBox, "languageSelector")
        table = shell.body().widget(0)
        self.assertIsInstance(table, QTreeWidget)
        self.assertEqual(bar.text(), "Translated   1/2")
        table.setCurrentItem(table.topLevelItem(0), 2)
        self.assertEqual(selector.currentIndex(), 1)
        self.assertEqual(bar.value(), 0)
        selector.setCurrentIndex(0)
        self.assertEqual(table.currentColumn(), 1)
        self.assertEqual(bar.value(), 1)
