"""Exercise the same routes and inspector actions as a file-manager preview."""

import json
import plistlib
import struct
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QWidget,
)

from qv.app import window as q
from qv.artcraft import craft, creative
from qv.documents import mail_preview
from qv.rendering import renderers
from tests.documents.test_expanded_previews import package, read
from tests.preview import test_data_views
from tests.support.qt import app


class Templates(unittest.TestCase):
    setUp = test_data_views.DataViews.setUp
    preview = test_data_views.DataViews.preview

    def labels(self, shell):
        return {v.text() for v in shell.inspector.findChildren(QLabel)}

    def test_routes_to_specialist_previews(self):
        for kind, extensions in {
            "office": "pptm ppsm potx potm dotm",
            "sheets": "xltx xltm",
            "mail": "emlx mbx vcs",
            "archive": "xpi oex crx safarixtz wacz cpio ar a z cab",
            "epub": "ibooks",
            "extra": "pages numbers odg odf sxi sxd sxw sxc stw idml thmx fodp fods fodt "
            "rss atom opml ofx qfx dbf enex loc trk",
            "text": "reg theme inf dsn ddl qry makefile sln proto graphql xsd wsdl xaml resx dtd iml vcproj",
        }.items():
            for ext in extensions.split():
                with self.subTest(ext=ext):
                    path = self.root / ("sample." + ext)
                    path.write_bytes(b"<gpx/>" if ext in ("loc", "trk") else b"example")
                    self.assertEqual(self.w.classify(str(path))[0], kind)

    def test_binary_headers_require_the_right_signature(self):
        shell = self.preview("math.wasm", b"\0asm\1\0\0\0")
        self.assertIn("WebAssembly", self.labels(shell))
        for ext in ("bin", "exe", "so", "o", "trk"):
            path = self.root / ("other." + ext)
            path.write_bytes(b"\0unrelated")
            self.assertNotEqual(self.w.classify(str(path))[0], "extra")

    def test_binary_has_a_readable_overview_and_the_original_hex_sample(self):
        shell = self.preview("math.wasm", b"\0asm\1\0\0\0")
        self.assertIn("Byte Sample", self.labels(shell))
        tabs = shell.body()
        self.assertEqual(
            [tabs.tabText(i) for i in range(tabs.count())], ["Overview", "Hex"]
        )
        self.assertIn(
            "math.wasm", {label.text() for label in tabs.widget(0).findChildren(QLabel)}
        )
        self.assertIn("00 61 73 6d", tabs.widget(1).toPlainText())
        self.assertNotIn("Install", [b.text() for b in shell.findChildren(QPushButton)])

    def test_office_aliases_use_the_configured_deck_reader(self):
        with patch.object(craft, "installed", return_value=True):
            for ext in ("pptm", "ppsm", "potx", "potm"):
                path = "slides." + ext
                self.assertEqual(craft.renderer(path, {}), "deckcraft")
                self.assertEqual(
                    craft.renderer(path, {"office_engine": "builtin"}), "builtin"
                )

    def test_ods_keeps_table_mode(self):
        path = self.root / "sheet.ods"
        path.touch()
        self.w.current_kind = "sheets"
        self.w.current_path = str(path)
        self.w._office_shell(str(path), QWidget(), 1, table=True)
        self.assertEqual(self.w._shell.current_mode, "Table")

    def test_designcraft_keeps_indesign_metadata(self):
        path = self.root / "book.idml"
        path.write_bytes(
            package(
                **{"designmap.xml": "<Document/>", "Stories/Story_1.xml": "<Story/>"}
            )
        )
        doc = creative._design(path)
        self.assertEqual(doc["properties"]["Stories"], "1")
        with (
            patch.object(craft, "installed", return_value=True),
            patch.object(q, "cache_read", return_value=None),
            patch.object(q, "cache_write"),
        ):
            self.w.show_files([str(path)])
            job = self.w._render_job
            job.frame(json.dumps(doc).encode())
            job.done(True, "")
            shell = self.w._shell
            self.assertIn("Resources", shell.available_modes)
            shell.activate_mode("Resources")
            search = shell.body().currentWidget().findChild(QLineEdit)
            search.ensurePolished()
            self.assertEqual(
                search.palette().base().color().name(), shell.theme["surface_alt"]
            )
            self.assertIsNotNone(
                shell.body()
                .currentWidget()
                .findChild(q.QTreeWidget, "packageResources")
            )

    def test_legacy_excel_template_uses_workbook_reader_when_available(self):
        with patch.object(craft, "installed", return_value=True):
            path = self.root / "book.xlt"
            path.write_bytes(b"example")
            self.assertEqual(self.w.classify(str(path))[0], "sheets")

    def test_macos_clipping_displays_plain_text_only(self):
        data = plistlib.dumps(
            {
                "UTI-Data": {
                    "public.utf8-plain-text": "Read <b>this</b>",
                    "other": "hidden",
                }
            },
            fmt=plistlib.FMT_BINARY,
        )
        shell = self.preview("example.textClipping", data)
        self.assertEqual(shell.body().toPlainText(), "Read <b>this</b>")
        self.assertTrue({"Text Clipping", "Words", "Characters"} <= self.labels(shell))
        self.assertNotIn("hidden", self.labels(shell))
        with self.assertRaises(ValueError):
            read("bad.textClipping", plistlib.dumps({"other": "hidden"}))

    def test_xliff_translation_selection(self):
        raw = '<xliff version="1.2"><file><body><trans-unit id="1"><source>Hi</source><target>Hola</target></trans-unit></body></file></xliff>'
        shell = self.preview("translations.xlz", package(**{"text.xlf": raw}))
        self.assertTrue(
            {"XLIFF", "Translated", "Translation", "Hola"} <= self.labels(shell)
        )
        progress = shell.inspector.findChild(QProgressBar)
        self.assertEqual((progress.value(), progress.maximum()), (1, 1))
        next(
            b
            for b in shell.inspector.findChildren(QPushButton)
            if b.text() == "Copy Target"
        ).click()
        self.assertEqual(app.clipboard().text(), "Hola")

    def test_dbf_has_typed_schema_and_selected_record(self):
        header = struct.pack("<B3xIHH20x", 3, 1, 97, 8)
        fields = struct.pack("<11sc4xB15x", b"NAME", b"C", 4)
        fields += struct.pack("<11sc4xB15x", b"AGE", b"N", 3)
        shell = self.preview("people.dbf", header + fields + b"\r Alex 12")
        self.assertTrue({"Schema", "Record", "Alex", "12"} <= self.labels(shell))
        schema = shell.body().widget(1)
        self.assertEqual(
            [schema.item(i, 1).text() for i in range(2)], ["Text", "Number"]
        )
        tabs = shell.body()
        self.assertEqual(tabs.tabText(2), "Record")
        next(
            b
            for b in shell.inspector.findChildren(QPushButton)
            if b.accessibleName() == "Number"
        ).click()
        self.assertIs(tabs.currentWidget(), schema)
        self.assertEqual(schema.currentRow(), 1)
        schema.cellDoubleClicked.emit(1, 0)
        self.assertEqual(tabs.currentIndex(), 0)
        self.assertEqual(tabs.widget(0).currentColumn(), 1)

    def test_transaction_amounts_sort_numerically(self):
        shell = self.preview(
            "activity.ofx",
            "<OFX><STMTTRN><TRNAMT>100</STMTTRN><STMTTRN><TRNAMT>20</STMTTRN></OFX>",
        )
        table = shell.findChild(QTableWidget)
        table.sortItems(3, q.Qt.AscendingOrder)
        self.assertEqual(table.item(0, 3).text(), "20")

    def test_statement_has_detail_and_group_pages_and_sorts_names(self):
        shell = self.preview(
            "activity.ofx",
            "<OFX><STMTTRN><NAME>Beta</STMTTRN><STMTTRN><NAME>Alpha</STMTTRN></OFX>",
        )
        tabs = shell.body()
        self.assertEqual(
            [tabs.tabText(i) for i in range(tabs.count())],
            ["Transactions", "Transaction", "Types"],
        )
        table = tabs.widget(0)
        table.sortItems(2, q.Qt.AscendingOrder)
        self.assertEqual(table.item(0, 2).text(), "Alpha")

    def test_structure_mode_is_available_even_without_a_lexer(self):
        path = self.root / "settings.ini"
        path.write_text("[Editor]\nfont=system\n")
        self.w.show_files([str(path)])
        self.w._render_job.frame(json.dumps({"text": path.read_text()}).encode())
        shell = self.w._shell
        self.assertIn("Structure", shell.available_modes)
        shell.activate_mode("Structure")
        self.assertIsNotNone(
            shell.body().currentWidget().findChild(QLineEdit, "outlineSearch")
        )
        shell.activate_mode("Source")
        self.assertIs(shell.body().currentWidget(), self.w._code_view)

    def test_invalid_binary_falls_back_to_byte_preview(self):
        path = self.root / "unrelated.class"
        path.write_bytes(b"\0not a class file")
        self.w.show_files([str(path)])
        self.w._render_job.done(False, "invalid")
        self.assertIn("Byte Sample", self.labels(self.w._shell))
        self.assertNotIn("Java Class", self.labels(self.w._shell))

    def test_private_key_does_not_open_in_keynote_or_hex(self):
        path = self.root / "private.key"
        path.write_text(
            "-----BEGIN PRIVATE KEY-----\nsecret\n-----END PRIVATE KEY-----"
        )
        self.assertIn(self.w.classify(str(path))[0], ("protected", "text"))
        self.w.show_files([str(path)])
        messages = [label.text() for label in self.w.panel.findChildren(QLabel)]
        self.assertTrue(any("private key" in message for message in messages))
        self.assertFalse(any("secret" in message for message in messages))
        with patch.dict(q.SETTINGS, enhanced_previews="off"):
            self.assertNotEqual(self.w.classify(str(path))[0], "extra")

    def test_package_inspector_and_browse_original_container(self):
        shell = self.preview(
            "slides.key", package(**{"Index/Slide-1.iwa": b"test", "Data/a.jpg": b""})
        )
        self.assertTrue({"Keynote", "Slides", "Resources"} <= self.labels(shell))
        self.assertIn(
            "Resources", [shell.body().tabText(i) for i in range(shell.body().count())]
        )
        next(
            b
            for b in shell.inspector.findChildren(QPushButton)
            if b.text() == "Browse Archive"
        ).click()
        self.assertEqual(self.w._render_job.request["op"], "archive")

    def test_flat_document_opens_on_readable_text(self):
        shell = self.preview(
            "page.fodt",
            "<document><body><text><p>First paragraph</p></text></body></document>",
        )
        self.assertIn("First paragraph", shell.body().currentWidget().toPlainText())
        self.assertIn("Flat XML", self.labels(shell))

    def test_mail_variants_keep_message_boundaries_and_hide_plist(self):
        msg = b"Subject: Test\r\n\r\nhello"
        emlx = str(len(msg)).encode() + b"    \n" + msg + b"<plist>hidden</plist>"
        self.assertEqual(mail_preview.decode(emlx, ".emlx")[0]["body"], "hello")
        with self.assertRaises(ValueError):
            mail_preview.decode(b"99999\nshort", ".emlx")
        self.assertEqual(
            len(
                mail_preview.decode((b"From person Monday\n" + msg + b"\n") * 2, ".mbx")
            ),
            2,
        )
        self.assertEqual(
            mail_preview.decode(b"BEGIN:VEVENT\nSUMMARY:Launch\nEND:VEVENT", ".vcs")[0][
                "title"
            ],
            "Launch",
        )

    def test_track_and_waypoint_gpx_aliases(self):
        for name in ("trip.loc", "route.trk"):
            doc = read(name, '<gpx><wpt lat="1" lon="2"/><wpt lat="4" lon="5"/></gpx>')
            self.assertEqual(doc["kind"], "GPX")
            self.assertTrue(doc["image_b64"])

    def test_feed_keeps_selection_and_copy_in_sync_with_filter(self):
        shell = self.preview(
            "items.rss",
            """<rss><channel>
        <item><title>First</title><link>https://example.org/a</link></item>
        <item><title>Second</title><link>https://example.org/b</link></item>
        </channel></rss>""",
        )
        search = shell.bar.findChild(QLineEdit, "facetSearch")
        table = shell.findChild(QTableWidget)
        copy = next(
            b
            for b in shell.inspector.findChildren(QPushButton)
            if b.text() == "Copy Link"
        )
        search.setText("second")
        self.assertTrue(table.isRowHidden(0))
        self.assertIn("Second", self.labels(shell))
        table.sortItems(0, q.Qt.DescendingOrder)
        self.assertFalse(table.isRowHidden(0))
        self.assertTrue(table.isRowHidden(1))
        copy.click()
        self.assertEqual(app.clipboard().text(), "https://example.org/b")
        search.setText("absent")
        self.assertFalse(copy.isEnabled())
        self.assertNotIn("Second", self.labels(shell))

    def test_transaction_filters_show_only_selected_type(self):
        shell = self.preview(
            "activity.qfx",
            """<OFX>
        <STMTTRN><TRNTYPE>DEBIT<TRNAMT>-5<NAME>Sample</STMTTRN>
        <STMTTRN><TRNTYPE>CREDIT<TRNAMT>10<NAME>Example</STMTTRN></OFX>""",
        )
        self.assertTrue(
            {"Transactions", "Types", "Transaction Types"} <= self.labels(shell)
        )
        next(
            b
            for b in shell.inspector.findChildren(QPushButton)
            if b.accessibleName() == "CREDIT"
        ).click()
        table = shell.findChild(QTableWidget)
        self.assertTrue(table.isRowHidden(0))
        self.assertFalse(table.isRowHidden(1))
        self.assertEqual(table.currentRow(), 1)

    def test_manifest_selects_its_entry_without_opening_code(self):
        path = self.root / "plugin.xpi"
        path.write_bytes(
            package(
                **{"script.js": "", "manifest.json": '{"name":"Example","version":"2"}'}
            )
        )
        self.w.show_files([str(path)])
        with path.open("rb") as stream:
            listing = renderers.list_archive(stream.fileno(), path.name)
        self.w._render_job.frame(json.dumps(listing).encode())
        shell = self.w._shell
        self.assertTrue(
            {"Firefox Extension", "Example", "Version"} <= self.labels(shell)
        )
        next(
            b
            for b in shell.inspector.findChildren(QPushButton)
            if b.text() == "Select Manifest"
        ).click()
        self.assertEqual(
            shell.body().currentItem().data(0, q.Qt.UserRole), "manifest.json"
        )
        app.processEvents()
        next(b for b in shell.inspector.findChildren(QPushButton) if b.text()=="Copy Entry Path" and b.isVisible()).click()
        self.assertEqual(app.clipboard().text(), "manifest.json")
        next(
            b
            for b in shell.inspector.findChildren(QPushButton)
            if b.text() == "Preview Manifest"
        ).click()
        self.assertEqual(self.w._render_job.request["member"], "manifest.json")
