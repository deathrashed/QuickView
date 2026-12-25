"""Sidebar pictures that show something particular to the kind of file."""

import unittest

from PySide6.QtWidgets import QWidget

from qv.documents import source_info
from qv.preview import gauges, views
from tests.preview import test_developer
from tests.support.qt import app


class Shapes(unittest.TestCase):
    setUp = test_developer.Preview.setUp
    open = test_developer.Preview.open
    frame = test_developer.Preview.frame

    def side(self, name, text):
        self.open(name, text)
        doc = {"text": text}
        source_info.enrich(doc, name)
        shell = self.frame(**doc)
        app.processEvents()
        return shell.inspector

    def test_code_has_no_unlabelled_bar_picture_of_its_lines(self):
        for text in ("a = 1\nlonger = 'xxxxxxxx'\n\nb\ncc\n", "def one():\n    if a:\n        pass\n"):
            panel = self.side("demo.py", text)
            self.assertIsNone(panel.findChild(QWidget, "lineTrend"))
            self.assertIsNone(panel.findChild(QWidget, "indentShape"))

    def test_an_empty_code_file_still_fills_the_sidebar(self):
        from qv.rendering.text import text_stats

        self.open("empty.py", "")
        shell = self.frame(text="", stats=text_stats(b"", ""))
        app.processEvents()
        self.assertIsNotNone(shell.inspector.findChild(QWidget, "inspRule"))

    def test_code_ranks_its_symbols_longest_first(self):
        text = "def one():\n    pass\n\ndef two():\n    a = 1\n    b = 2\n    c = 3\n    return a\n"
        ranked = self.side("demo.py", text).findChild(QWidget, "symbolSizes")
        self.assertEqual(ranked.accessibleName(), "two() · 5 lines, one() · 3 lines")

    def test_methods_inside_a_class_are_ranked_rather_than_the_class(self):
        text = "class A:\n    def one(self):\n        pass\n\n    def two(self):\n        a = 1\n        b = 2\n        pass\n"
        ranked = self.side("demo.py", text).findChild(QWidget, "symbolSizes")
        self.assertEqual([row[0] for row in ranked.rows], ["two(self)", "one(self)"])

    def test_a_dockerfile_counts_each_kind_of_instruction(self):
        panel = self.side("Dockerfile", "FROM node\nRUN a\nRUN b \\\n    c\n# RUN no\nCOPY . .\n")
        mix = panel.findChild(QWidget, "instructionMix")
        self.assertEqual(mix.accessibleName(), "RUN 2 · FROM 1 · COPY 1")

    def test_unknown_bytes_show_how_their_values_spread(self):
        shell = views.Shell(self.w.theme, "file")
        self.addCleanup(shell.deleteLater)
        self.w._byte_sample(shell, bytes(range(256)) * 2 + b"\0" * 10)
        histogram = shell.inspector.findChild(gauges.Histogram)
        self.assertEqual(len(histogram.counts), 32)
        self.assertEqual((histogram.counts[0], histogram.counts[-1]), (26, 16))

    def test_a_document_weighs_each_section_by_words(self):
        html = '<p>intro</p><h1 id="a">Start <em>here</em></h1><p>one two three</p><h2 id="b">More</h2><p>four</p>'
        self.assertEqual(gauges.section_words(html), [("Start here", 3), ("More", 1)])
