"""Sidebars say each thing once and leave out what carries no information."""

import json
import sqlite3
import unittest

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from qv.documents import source_info
from qv.preview import views
from qv.rendering import renderers
from tests.preview import test_data_views, test_developer
from tests.support.qt import app


def labels(inspector):
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    return {w.accessibleName() if isinstance(w, views.FitLabel) else w.text()
            for w in inspector.findChildren(QLabel)}


def heads(inspector):
    return {b.accessibleName(): b for b in inspector.findChildren(QPushButton, "inspHead")}


class Code(unittest.TestCase):
    setUp = test_developer.Preview.setUp
    open = test_developer.Preview.open
    frame = test_developer.Preview.frame

    def test_facts_and_outline_share_one_section(self):
        text = "import os\nclass Demo:\n    def go(self): pass\n"
        self.open("demo.py", text)
        doc = {"text": text}
        source_info.enrich(doc, "demo.py")
        panel = self.frame(**doc).inspector
        self.assertIn("Code", heads(panel))
        self.assertFalse({"Script", "Outline", "Structure"} & set(heads(panel)))
        self.assertNotIn("Lines", labels(panel))  # the header has it
        tabs = {b.text(): b for b in panel.findChildren(QPushButton)
                if b.accessibleDescription() == "Code View"}
        self.assertEqual(list(tabs), ["Summary", "Outline"])
        self.assertNotIn("Measure by Size", [b.accessibleName() for b in panel.findChildren(QPushButton)])
        self.assertIn("Classes", labels(panel))
        tabs["Outline"].click()
        self.assertNotIn("Classes", labels(panel))
        self.assertTrue(any("go" in text for text in labels(panel)))


class Data(unittest.TestCase):
    setUp = test_data_views.DataViews.setUp
    preview = test_data_views.DataViews.preview

    def test_json_overview_does_not_repeat_the_header(self):
        panel = self.preview("a.json", '{"a": {"b": 1}}').inspector
        self.assertFalse({"Top-Level Keys", "Depth"} & labels(panel))

    def test_a_column_of_unique_values_says_so_without_bars(self):
        panel = self.preview("a.csv", "name\nx\ny\nz\n").inspector
        app.processEvents()
        self.assertIn("All values are unique.", labels(panel))
        self.assertIsNone(panel.findChild(QWidget, "distributionBars"))

    def test_highlight_range_starts_closed_and_stays_open_once_opened(self):
        db = sqlite3.connect(self.root / "a.db")
        db.executescript("create table t(v integer); insert into t values(1),(2),(3);")
        db.close()
        panel = self.preview("a.db", None).inspector
        head = heads(panel)["Highlight Range"]
        self.assertFalse(head.isChecked())
        head.click()
        panel.clear()
        panel.section("Highlight Range", collapsed=True)
        self.assertTrue(panel._sections[-1].isChecked())


class Notes(unittest.TestCase):
    setUp = test_developer.Preview.setUp

    def test_markdown_details_do_not_repeat_format_and_words(self):
        from qv.documents import notes_ui

        path = self.root / "a.md"
        path.write_text("# Title\n\nSome words here.\n")
        with path.open("rb") as source:
            doc = renderers.markdown_html(source.fileno(), path.name)
        notes_ui.show_note(self.w, str(path), QWidget(), doc, lambda slug: None)
        found = labels(self.w._shell.inspector)
        self.assertIn("Headings", found)
        self.assertFalse({"Format", "Words"} & found)


class Archive(unittest.TestCase):
    setUp = test_developer.Preview.setUp

    def test_no_empty_ring_when_compression_saved_nothing(self):
        path = self.root / "a.zip"
        path.write_bytes(b"x" * 100)
        self.w.show_files([str(path)])
        self.w._render_job.frame(json.dumps({"entries": [["a.txt", 100, False, 100]]}).encode())
        app.processEvents()
        self.assertIsNone(self.w._shell.inspector.findChild(QWidget, "compressionRing"))


class Image(unittest.TestCase):
    setUp = test_developer.Preview.setUp

    def test_file_size_stays_in_the_header_when_it_is_narrow(self):
        path = self.root / "a.png"
        path.write_bytes(b"x" * 100)
        self.w.current_kind = "image"
        shell = self.w._make_shell(self.w._file_icon(str(path)), ("Image", "Histogram", "EXIF"), "Image")
        meta = {"width": 2400, "height": 1600, "mode": "RGB", "format": "PNG"}
        self.w._populate_image_inspector(str(path), shell, meta, "", path.stat())
        self.w._shell.window().show()
        self.w.set_panel_size(680, 720)
        app.processEvents()
        shown = {w.text() for w in self.w._shell.bar.findChildren(QLabel) if w.isVisible()}
        self.assertIn("Size", shown)
