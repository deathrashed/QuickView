import io
import struct
import tempfile
import unittest
import zipfile

from qv.documents import template_tables


def read(ext, data):
    with tempfile.TemporaryFile() as stream:
        stream.write(data.encode() if isinstance(data, str) else data)
        stream.flush()
        return template_tables.decode(stream.fileno(), ext)


class TemplateTables(unittest.TestCase):
    def test_rss_and_namespaced_atom(self):
        rss = read(
            ".rss",
            """<rss><channel><title>Site</title><item>
            <title>One &amp; Two</title><pubDate>Monday</pubDate>
            <link>https://example.org</link></item></channel></rss>""",
        )
        self.assertEqual(
            rss["rows"], [["One & Two", "Monday", "", "https://example.org"]]
        )
        atom = read(
            ".atom",
            """<feed xmlns="http://www.w3.org/2005/Atom"><entry>
            <title>Entry</title><updated>2026</updated><author><name>Alex</name></author>
            <link rel="self" href="feed"/><link href="article"/></entry></feed>""",
        )
        self.assertEqual(atom["rows"], [["Entry", "2026", "Alex", "article"]])

    def test_nested_outline_and_note_metadata(self):
        doc = read(
            ".opml",
            """<opml><body><outline text="News">
          <outline title="Local" xmlUrl="feed" htmlUrl="site"/></outline></body></opml>""",
        )
        self.assertEqual(
            doc["rows"], [["News", "1", "", ""], ["Local", "2", "feed", "site"]]
        )
        self.assertEqual(dict(doc["stats"])["Subscriptions"], 1)
        notes = read(
            ".enex",
            """<!DOCTYPE en-export SYSTEM "https://example.invalid/dtd">
            <en-export><note><title>Note</title><created>Yesterday</created>
            <tag>Travel</tag><resource><data>private</data></resource></note></en-export>""",
        )
        self.assertEqual(notes["rows"], [["Note", "Yesterday", "", "Travel", "1"]])
        self.assertNotIn("private", str(notes))

    def test_reject_entities_wrong_roots_and_unbounded_input(self):
        bad = '<!DOCTYPE rss [<!ENTITY x SYSTEM "file:///etc/passwd">]><rss>&x;</rss>'
        for value in (bad, bad.encode("utf-16"), "<html/>", "<rss>", b"x" * 4194305):
            with self.assertRaises(ValueError):
                read(".rss", value)

    def test_limits(self):
        doc = read(
            ".rss",
            "<rss><channel>"
            + ("<item><title>" + "a" * 1500 + "</title></item>") * 1001
            + "</channel></rss>",
        )
        self.assertEqual(len(doc["rows"]), 1000)
        self.assertLess(len(doc["rows"][0][0]), 1500)
        self.assertTrue(doc["notice"])

    def test_sgml_and_xml_transactions_only(self):
        for ext, header, close in (
            (".ofx", "OFXHEADER:100\n", False),
            (".qfx", "", True),
        ):
            fields = [
                ("DTPOSTED", "20260315120000"),
                ("TRNTYPE", "DEBIT"),
                ("NAME", "A &amp; B"),
                ("TRNAMT", "-4.50"),
                ("MEMO", "Tea"),
            ]
            tags = "".join(
                f"<{k}>{v}" + (f"</{k}>" if close else "") for k, v in fields
            )
            doc = read(
                ext,
                header
                + "<OFX><ACCTID>private</ACCTID><STMTTRN>"
                + tags
                + "</STMTTRN><LEDGERBAL><BALAMT>private</BALAMT></LEDGERBAL></OFX>",
            )
            self.assertEqual(
                doc["rows"], [["2026-03-15", "DEBIT", "A & B", "-4.50", "Tea"]]
            )
            self.assertNotIn("private", str(doc))
            self.assertTrue(all(isinstance(value, int) for _, value in doc["stats"]))

    def test_dbf_skips_deleted_and_rejects_invalid_lengths(self):
        header = struct.pack("<B3xIHH20x", 3, 2, 97, 8)
        fields = struct.pack("<11sc4xB15x", b"NAME", b"C", 4)
        fields += struct.pack("<11sc4xB15x", b"AGE", b"N", 3)
        data = header + fields + b"\r*Gone 30 Alex 12"
        doc = read(".dbf", data)
        self.assertEqual(doc["headers"], ["NAME", "AGE"])
        self.assertEqual(doc["rows"], [["Alex", "12"]])
        for invalid in (data[:-1], data[:10] + b"\x07" + data[11:]):
            with self.assertRaises(ValueError):
                read(".dbf", invalid)
        self.assertEqual(
            read(".dbf", data.replace(b" Alex", b"\0Alex"))["rows"], doc["rows"]
        )

    def test_wide_dbf_has_byte_limit(self):
        header = struct.pack("<B3xIHH20x", 3, 1000, 33 + 32 * 20, 5001)
        field = struct.pack("<11sc4xB15x", b"NAME", b"C", 250)
        doc = read(".dbf", header + field * 20 + b"\r" + (b" " + b"x" * 5000) * 1000)
        self.assertLess(len(doc["rows"]), 1000)
        self.assertTrue(doc["notice"])

    def test_xlz_translation_units(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr(
                "sample.xlf",
                """<xliff xmlns="urn:oasis:names:tc:xliff:document:1.2">
            <file><body><trans-unit id="1"><source>Hello <g>world</g>!</source>
            <target state="final">Bonjour !</target></trans-unit></body></file>
            <file><body><trans-unit id="2"><source>Next</source></trans-unit></body></file></xliff>""",
            )
        doc = read(".xlz", buf.getvalue())
        self.assertEqual(doc["kind"], "XLIFF")
        self.assertEqual(
            doc["rows"],
            [
                ["1", "Hello world!", "Bonjour !", "final"],
                ["2", "Next", "", "Untranslated"],
            ],
        )
        self.assertEqual(dict(doc["stats"]), {"Units": 2, "Translated": 1})

    def test_xlz_rejects_untrusted_xml(self):
        for xml in (
            "<rss/>",
            '<!DOCTYPE xliff [<!ENTITY x "abc">]><xliff>&x;</xliff>',
            " " * (4194305),
        ):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("sample.xliff", xml)
            with self.assertRaises(ValueError):
                read(".xlz", buf.getvalue())

    def test_xlz_counts_include_units_beyond_preview(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr(
                "sample.xlf",
                "<xliff>"
                + "<trans-unit><target>T</target></trans-unit>" * 1001
                + "</xliff>",
            )
        doc = read(".xlz", buf.getvalue())
        self.assertEqual(len(doc["rows"]), 1000)
        self.assertEqual(dict(doc["stats"]), {"Units": 1001, "Translated": 1001})
