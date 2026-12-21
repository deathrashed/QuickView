"""ZIP document previews through the worker's package decoder."""

import base64
import io
import plistlib
import tempfile
import unittest
import zipfile

from PIL import Image


def read(ext, files):
    from qv.documents.template_packages import decode

    with tempfile.TemporaryFile() as stream:
        if isinstance(files, bytes):
            stream.write(files)
        else:
            with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
                for name, data in files.items():
                    archive.writestr(name, data)
        stream.flush()
        return decode(stream.fileno(), ext)


class TemplatePackages(unittest.TestCase):
    def test_keynote_preview_and_slide_count_exclude_master_and_private_ids(self):
        preview = io.BytesIO()
        Image.new("RGB", (2000, 1000), "red").save(preview, "JPEG")
        doc = read(
            ".key",
            {
                "preview.jpg": preview.getvalue(),
                "Index/Slide-23.iwa": b"",
                "Index/Slide-84.iwa": b"",
                "Index/MasterSlide-1.iwa": b"",
                "Data/video.mov": b"",
                "Metadata/Properties.plist": plistlib.dumps(
                    {"fileFormatVersion": "12", "privateUUID": "secret"}
                ),
            },
        )
        self.assertEqual(doc["kind"], "Keynote")
        self.assertEqual(dict(doc["stats"])["Slides"], "2")
        self.assertEqual(dict(doc["rows"])["Resources"], "1")
        self.assertEqual(dict(doc["rows"])["Format Version"], "12")
        self.assertNotIn("secret", str(doc))
        with Image.open(io.BytesIO(base64.b64decode(doc["image_b64"]))) as image:
            self.assertEqual((image.format, image.size), ("PNG", (1500, 750)))

    def test_non_zip_key_is_never_previewed(self):
        with self.assertRaises((ValueError, zipfile.BadZipFile)):
            read(".key", b"-----BEGIN PRIVATE KEY-----")

    def test_legacy_sheet_text_names_and_counts_without_a_thumbnail(self):
        doc = read(
            ".sxc",
            {
                "content.xml": '<!DOCTYPE doc SYSTEM "ignored.dtd"><doc xmlns:t="urn:table">'
                '<t:table t:name="Sales"><p>Orders</p></t:table></doc>',
                "meta.xml": '<doc><document-statistic cell-count="22"/></doc>',
                "styles.xml": '<doc><properties page-width="21cm" page-height="29cm"/></doc>',
            },
        )
        self.assertIn("Orders", doc["source"])
        rows = dict(doc["rows"])
        self.assertEqual(rows["Sheet Names"], "Sales")
        self.assertEqual(rows["Cells"], "22")
        self.assertEqual(rows["Page Size"], "21cm × 29cm")

    def test_bad_thumbnail_and_unsafe_xml_do_not_hide_formula(self):
        doc = read(
            ".odf",
            {
                "content.xml": "<math><annotation>x + 1</annotation></math>",
                "meta.xml": '<!DOCTYPE doc [<!ENTITY x "secret">]><doc><title>&x;</title></doc>',
                "Thumbnails/thumbnail.png": b"invalid",
                "styles.xml": b" " * (8 << 20) + b'<p page-width="1" page-height="2"/>',
            },
        )
        self.assertNotIn("image_b64", doc)
        self.assertEqual(doc["source"], "x + 1")
        self.assertNotIn("secret", str(doc))
        self.assertNotIn("Page Size", dict(doc["rows"]))

    def test_indesign_page_geometry_and_story_text(self):
        doc = read(
            ".idml",
            {
                "Resources/Preferences.xml": '<doc><DocumentPreference PageWidth="612" PageHeight="792" PagesPerDocument="3"/></doc>',
                "Spreads/Spread_u1.xml": "",
                "Stories/Story_u2.xml": "<Story><Content>Headline</Content></Story>",
            },
        )
        self.assertEqual(dict(doc["rows"])["Page Size"], "612 × 792 pt")
        self.assertEqual(dict(doc["stats"])["Pages"], "3")
        self.assertEqual(doc["source"], "Headline")

    def test_theme_reports_layouts_and_typefaces(self):
        doc = read(
            ".thmx",
            {
                "theme/slideLayouts/slideLayout1.xml": "",
                "theme/slideLayouts/_rels/slideLayout1.xml.rels": "",
                "theme/theme/theme1.xml": '<theme name="Paper"><majorFont><latin typeface="Georgia"/></majorFont></theme>',
            },
        )
        self.assertEqual(dict(doc["stats"])["Layouts"], "1")
        self.assertEqual(dict(doc["rows"])["Heading Font"], "Georgia")

    def test_broken_properties_leave_web_preview_and_table_tiles_usable(self):
        preview = io.BytesIO()
        Image.new("RGB", (200, 100)).save(preview, "JPEG")
        doc = read(
            ".numbers",
            {
                "Metadata/Properties.plist": b'<?xml version="1.0"?><plist>',
                "preview.jpg": b"broken",
                "preview-web.jpg": preview.getvalue(),
                "Index/Tables/Tile.iwa": b"",
                "Index/Tables/DataList.iwa": b"",
            },
        )
        self.assertEqual(dict(doc["rows"])["Preview"], "200 × 100 px")
        self.assertEqual(dict(doc["stats"])["Table Tiles"], "1")

    def test_nested_paragraphs_do_not_duplicate_text(self):
        doc = read(".sxw", {"content.xml": "<doc><p>Outer <p>inner</p></p></doc>"})
        self.assertEqual(doc["source"].count("inner"), 1)

    def test_flat_writer_shows_body_without_embedded_image_bytes(self):
        doc = read(
            ".fodt",
            b"""<document xmlns:t="urn:text">
          <meta><document-statistic word-count="2"/></meta>
          <master-page><t:p>Header</t:p></master-page>
          <body><text><t:p>Actual <span>text</span><image><binary-data>AAAA</binary-data></image></t:p></text></body>
        </document>""",
        )
        self.assertEqual(doc["source"], "Actual text")
        self.assertEqual(dict(doc["rows"])["Words"], "2")
        self.assertEqual(doc["stats"][0], ["Words", "2"])
        self.assertNotIn("Package Files", dict(doc["rows"]))

    def test_flat_presentation_uses_slide_layout_instead_of_notes(self):
        doc = read(
            ".fodp",
            b"""<document>
          <page-layout name="notes"><properties page-width="8in" page-height="11in"/></page-layout>
          <page-layout name="wide"><properties page-width="16in" page-height="9in"/></page-layout>
          <master-page name="Default" page-layout-name="wide"/>
          <body><presentation><page master-page-name="Default"><p>Welcome</p></page><page/></presentation></body>
        </document>""",
        )
        self.assertEqual(dict(doc["stats"])["Slides"], "2")
        self.assertEqual(dict(doc["rows"])["Page Size"], "16in × 9in")
        self.assertEqual(doc["source"], "Welcome")

    def test_flat_spreadsheet_skips_chart_cache_and_preserves_cell_boundaries(self):
        doc = read(
            ".fods",
            b"""<document><body><spreadsheet>
          <table name="Sales"><object><table name="local-table"><p>cached</p></table></object>
          <table-row><table-cell><p>Total</p></table-cell><table-cell value="12"/></table-row>
          </table><table name="Costs"/></spreadsheet></body></document>""",
        )
        self.assertEqual(dict(doc["stats"])["Sheets"], "2")
        self.assertEqual(dict(doc["rows"])["Sheet Names"], "Sales, Costs")
        self.assertIn("Total\t12", doc["source"])
        self.assertNotIn("cached", doc["source"])

    def test_flat_documents_reject_entities_and_oversized_input(self):
        for data in (
            b'<!DOCTYPE doc [<!ENTITY x "bad">]><doc>&x;</doc>',
            b"<doc/>" + b" " * (8 << 20),
        ):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                read(".fodt", data)

    def test_unrelated_zip_is_not_a_document_package(self):
        from qv.documents.template_packages import FLAT, KINDS

        for ext in KINDS.keys() - FLAT.keys():
            with self.subTest(ext=ext), self.assertRaises(ValueError):
                read(
                    ext,
                    {
                        "preview.jpg": b"",
                        "content.xml": "<unrelated/>",
                        "Data/a.jpg": b"",
                    },
                )

    def test_mismatched_package_signatures_are_rejected(self):
        for ext, files in (
            (
                ".sxc",
                {
                    "content.xml": '<document-content class="text"><body><p>Text</p></body></document-content>'
                },
            ),
            (
                ".odg",
                {
                    "content.xml": "<document-content><body><text/></body></document-content>"
                },
            ),
            (
                ".odf",
                {
                    "content.xml": "<document-content><body><drawing/></body></document-content>"
                },
            ),
            (".key", {"Index/Tables/Tile.iwa": b""}),
            (".numbers", {"Index/Slide-1.iwa": b""}),
            (".pages", {"Index/Slide-1.iwa": b""}),
            (".thmx", {"theme/theme/theme1.xml": "<unrelated/>"}),
            (".idml", {"Resources/Preferences.xml": "<unrelated/>"}),
        ):
            with self.subTest(ext=ext), self.assertRaises(ValueError):
                read(ext, files)

    def test_minimal_keynote_and_flat_writer_are_recognized(self):
        keynote = read(".key", {"Index/Slide-1.iwa": b"test", "Data/a.jpg": b""})
        self.assertEqual(dict(keynote["rows"])["Slides"], "1")
        flat = read(
            ".fodt", b"<document><body><text><p>Body</p></text></body></document>"
        )
        self.assertEqual(flat["source"], "Body")

    def test_resource_listing_omits_unsafe_members_and_keeps_exact_paths(self):
        link = zipfile.ZipInfo("linked.jpg")
        link.external_attr = 0o120777 << 16
        doc = read(
            ".key",
            {
                "Index/Slide-1.iwa": b"",
                "Data/": b"",
                "Data/Photo 1.jpg": b"jpeg",
                "Data/../escape.txt": b"",
                "Data\\bad.txt": b"",
                "Data/\n.txt": b"",
                "/absolute.png": b"",
                "C:/bad.txt": b"",
                "a/" * 99 + "deep": b"",
                link: b"target",
            },
        )
        self.assertEqual(
            dict(doc["resources"]), {"Data/Photo 1.jpg": 4, "Index/Slide-1.iwa": 0}
        )

    def test_resource_cap_preserves_exact_package_count(self):
        doc = read(
            ".pages",
            {"Index/Document.iwa": b"", **{f"Data/{n}.png": b"x" for n in range(520)}},
        )
        self.assertEqual(len(doc["resources"]), 500)
        self.assertEqual(dict(doc["rows"])["Package Files"], "521")

    def test_duplicate_member_names_are_ambiguous_and_not_browsable(self):
        with self.assertWarns(UserWarning):
            doc = read(
                ".key",
                {
                    "Index/Slide-1.iwa": b"",
                    zipfile.ZipInfo("a.png"): b"first",
                    zipfile.ZipInfo("a.png"): b"second",
                },
            )
        self.assertEqual(doc["resources"], [["Index/Slide-1.iwa", 0]])
