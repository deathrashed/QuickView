"""Fixes from the UI review: one screen per program, no repeated facts, no empty charts."""

import os
import struct
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QLabel, QPushButton, QTableWidget, QTabWidget, QWidget

from qv.app import window as q
from tests.preview import test_data_views
from tests.support.qt import app

ELF = b"\x7fELF\x02\x01\x01" + bytes(9) + struct.pack("<HH", 3, 0x3E) + bytes(400)


class ReviewFixes(unittest.TestCase):
    setUp, preview = test_data_views.DataViews.setUp, test_data_views.DataViews.preview

    def buttons(self, shell):
        return [b.text() for b in shell.findChildren(QPushButton)]

    def labels(self, widget):
        return [label.text() for label in widget.findChildren(QLabel)]

    def program(self, name, mode):
        path = self.root / name
        path.write_bytes(ELF)
        path.chmod(mode)
        return path

    @patch("shutil.which", lambda name: "/usr/bin/" + name)
    def test_an_executable_bin_file_gets_the_program_screen(self):
        self.w.show_files([str(self.program("tool.bin", 0o755))])
        app.processEvents()
        self.assertIn("Run Program", self.buttons(self.w._shell))
        self.assertEqual(self.w._shell.available_modes[:2], ("Overview", "Hex"))

    def test_a_library_switches_views_from_the_header_like_other_files(self):
        (self.root / "lib.so").write_bytes(Path("/usr/bin/true").read_bytes())
        shell = self.preview("lib.so", None)
        self.assertEqual(shell.available_modes, ("Overview", "Hex"))
        self.assertIsNone(shell.body().findChild(QTabWidget))
        shell.activate_mode("Hex")
        self.assertIn("7f 45 4c 46", shell.body().currentWidget().toPlainText().lower())

    def test_program_body_does_not_repeat_the_header(self):
        self.w.show_files([str(self.program("tool", 0o755))])
        app.processEvents()
        shown = " ".join(self.labels(self.w._shell.body().widget(0)))
        self.assertNotIn("Size ", shown)
        self.assertNotIn("MIME type", shown)
        self.assertIn("Architecture", shown)

    def test_image_sidebar_does_not_repeat_the_header(self):
        path = self.root / "a.png"
        path.write_bytes(b"x")
        self.w.current_path, self.w.current_kind = str(path), "image"
        shell = self.w._make_shell(self.w._file_icon(str(path)))
        meta = {"width": 40, "height": 20, "format": "PNG", "mode": "RGB"}
        self.w._populate_image_inspector(str(path), shell, meta, "40 × 20", os.stat(path))
        shown = self.labels(shell.inspector)
        self.assertNotIn("Dimensions", shown)
        self.assertNotIn("Format", shown)
        self.assertIn("Aspect ratio", shown)

    def test_a_two_node_document_draws_no_charts(self):
        shell = self.preview("one.json", '{"a": 1}')
        self.assertIsNone(shell.inspector.findChild(QWidget, "valueTypes"))
        heads = [b.accessibleName() for b in shell.inspector.findChildren(QPushButton, "inspHead")]
        self.assertNotIn("Node Levels", heads)
        self.assertNotIn("Value Types", heads)

    def test_a_breakdown_of_one_kind_draws_no_ring(self):
        self.w.show_files([str(self.program("a.bin", 0o644))])
        shell = self.w._make_shell("folder")
        shell.inspector.stack([("Code", 10, "10 B", "#ff0000")], on_select=lambda _: None)
        self.assertIsNone(shell.inspector.findChild(QWidget, "contentsRing"))

    def test_a_wide_table_asks_for_a_window_that_holds_every_column(self):
        rows = "\n".join(f"Item {i},{i},{i}.5,2026-01-{i % 27 + 1:02},Paris" for i in range(30))
        with patch.object(q.QuickView, "screen_avail", lambda _: QRect(0, 0, 1920, 1080)):
            shell = self.preview("sales.csv", "name,units,price,date,city\n" + rows)
        table = shell.body().findChild(QTableWidget) or shell.body()
        columns = sum(table.columnWidth(c) for c in range(table.columnCount()))
        self.assertGreaterEqual(self.w._panel_size.width() - 48, columns + shell.side_width + 40)

    def test_number_column_lines_say_what_they_plot(self):
        shell = self.preview("n.csv", "name,units\na,1\nb,5\nc,2\nd,9\n")
        self.assertIn("units, row by row", self.labels(shell.inspector))

    def test_edit_is_offered_once(self):
        shell = self.preview("n.csv", "name,units\na,1\nb,5\n")
        self.assertNotIn("Edit Text", self.buttons(shell))

    def test_sizes_are_written_the_same_way_everywhere(self):
        self.assertEqual(q.human_size(35600), q.views.human_size(35600))


if __name__ == "__main__":
    unittest.main()
