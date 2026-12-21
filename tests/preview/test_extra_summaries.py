"""Inspector summaries use bounded worker metadata, never document contents."""

import io
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from PIL import Image
from PySide6.QtWidgets import QLabel

from qv.documents import extra_formats
from tests.documents.test_expanded_previews import package
from tests.preview import test_data_views


class ExtraSummaries(unittest.TestCase):
    setUp = test_data_views.DataViews.setUp
    preview = test_data_views.DataViews.preview

    def details(self, name, data):
        inspector = self.preview(name, data).inspector
        labels = [label.text() for label in inspector.findChildren(QLabel)]
        self.assertNotIn("private", str(labels))
        return set(labels)

    def test_notebook_counts_saved_cells_without_showing_outputs(self):
        labels = self.details("example.ipynb", json.dumps({"cells": [
            {"cell_type": "code", "source": "private", "execution_count": 0,
             "outputs": [{"text": "private"}]},
            {"cell_type": "markdown", "source": "<img src='private'>"},
            {"cell_type": "code", "source": "private"},
        ]}))
        self.assertTrue({"Cells", "3", "Code", "2", "Markdown", "Executed", "1"} <= labels)

    def test_palette_and_gradient_count_distinct_colours(self):
        labels = self.details("colours.gpl", "255 0 0 private\n255 0 0 private\n0 0 0")
        self.assertTrue({"Colours", "3", "Unique Colours", "2"} <= labels)
        labels = self.details("ramp.ggr", "0 0.5 1 0 0 0 1 1 1 1 1 0 0")
        self.assertTrue({"Stops", "2", "Segments", "1"} <= labels)

    def test_comic_page_position_excludes_member_names(self):
        image = io.BytesIO()
        Image.new("RGB", (10, 10)).save(image, "PNG")
        labels = self.details("book.cbz", package(**{
            "private1.png": image.getvalue(), "private2.png": image.getvalue(),
        }))
        self.assertTrue({"Page", "1 of 2"} <= labels)

    def test_diagram_uses_decoded_shape_counts(self):
        labels = self.details("graph.drawio", """
            <mxGraphModel><root>
              <mxCell id="1" value="private" vertex="1">
                <mxGeometry x="5" y="10" width="30" height="15"/>
              </mxCell>
            </root></mxGraphModel>""")
        self.assertTrue({"Pages", "Shapes", "1"} <= labels)

    def test_source_summary_excludes_html_and_private_text(self):
        labels = self.details("note.tex", "hello\nprivate\n")
        self.assertTrue({"Source Lines", "2", "Characters", "14"} <= labels)

    def test_untrusted_text_is_not_a_statistic(self):
        doc = {"kind": "Torrent", "stats": [
            ["Piece Bytes", "private"], ["Files", "1,000+"], ["Trackers", "<img>"],
        ]}
        self.assertEqual(extra_formats._summary(doc, {}), {"Files": "1,000+"})

    @unittest.skipUnless(shutil.which("fc-match"), "No fontconfig")
    def test_font_family_count_and_axes(self):
        path = Path(subprocess.check_output(["fc-match", "-f", "%{file}", "sans"], text=True))
        labels = self.details("sample.ttf", path.read_bytes())
        self.assertTrue({"Family", "Families", "Variable Axes"} <= labels)

    def test_score_uses_counts_and_omits_free_text_fields(self):
        labels = self.details("example.musicxml", """
            <score-partwise><movement-title>private</movement-title>
            <identification><creator type="composer">private</creator></identification>
            <part id="a"><measure/><measure/></part></score-partwise>""")
        self.assertTrue({"Parts", "1", "Measures", "2"} <= labels)

    def test_patch_counts_without_diff_contents(self):
        labels = self.details("fix.patch", "--- a\n+++ b\n@@ -1 +1,2 @@\n-private\n+ok\n+ok")
        self.assertTrue({"Files", "Added", "2", "Removed", "1"} <= labels)
